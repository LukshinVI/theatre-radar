import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from theatre_radar import activity, sales_calendar as cal, sales_reminders as rem
from theatre_radar.bot_commands import Target
from theatre_radar.button_bot import Update
from theatre_radar.role_bot import RoleBot
from theatre_radar.storage import Store


class RoleTests(unittest.TestCase):
    now = datetime(2026,12,5,tzinfo=timezone.utc)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"roles.db"
        self.store = Store(self.path)
        self.addCleanup(lambda:self.store.close())
        self.targets = (Target("show","Учебный спектакль","production_id","mock"),)
        self.counter = 0
        self.open_bots()

    def open_bots(self):
        self.admin = RoleBot(self.store,self.targets,admin=101,recipient=202,actor=101)
        self.user = RoleBot(self.store,self.targets,admin=101,recipient=202,actor=202)

    def send(self,bot,text=None,callback=None):
        self.counter += 1
        self.last = Update(self.counter,bot.owner,bot.owner,"private",text,callback)
        return bot.handle(self.last,self.now)

    def click(self,bot,p,label):
        return self.send(bot,callback=next(b.data for b in p.buttons if b.label==label))

    def test_calendar_shared_and_role_guard(self):
        p = self.click(self.admin,self.send(self.admin,"/start"),"📅 Управление календарём")
        p = self.click(self.admin,p,"Добавить начало продаж")
        p = self.click(self.admin,p,"Учебный спектакль")
        p = self.send(self.admin,"07.12.2026 03:00")
        p = self.send(self.admin,"Учебный период")
        p = self.click(self.admin,p,"Без ссылки")
        save = next(b.data for b in p.buttons if b.label=="Сохранить объявление")
        self.send(self.user,"/start")
        self.assertIn("устарело",self.send(self.user,callback=save).text)
        p = self.click(self.admin,p,"Сохранить объявление")
        self.assertIn("сохранено",p.text)
        self.assertEqual(cal.entries(self.store,"101"),())
        sale = cal.entries(self.store,"202")[0]
        p = self.click(self.user,self.send(self.user,"/start"),"📅 Календарь продаж")
        self.assertNotIn("Добавить начало продаж",[b.label for b in p.buttons])
        p = self.click(self.user,p,"07.12 03:00 · Учебный спектакль")
        self.assertNotIn("Исправить",[b.label for b in p.buttons])
        self.assertNotIn("Удалить объявление",[b.label for b in p.buttons])
        p = self.click(self.user,p,"Включить напоминания")
        self.assertTrue(rem.active(self.store,"202",sale.id,sale.revision))
        p = self.click(self.admin,self.send(self.admin,"/start"),"📅 Управление календарём")
        p = self.click(self.admin,p,"07.12 03:00 · Учебный спектакль")
        self.assertNotIn("Отключить напоминания",[b.label for b in p.buttons])
        for bot,action in ((self.user,["sale_remove",sale.id,sale.revision]),
                           (self.admin,["sale_remind",sale.id,sale.revision]),
                           (self.user,["status"]),(self.admin,["save"])):
            with self.assertRaises(ValueError):
                bot._action(self.now,action,{})
        self.assertEqual(cal.entries(self.store,"202"),(sale,))

    def test_read_only_inspection_audit_and_restart(self):
        p = self.send(self.user,"/start")
        self.assertIn("Администратор видит",p.text)
        p = self.click(self.user,p,"🎭 Добавить подписку")
        p = self.click(self.user,p,"Учебный спектакль")
        p = self.click(self.user,p,"1")
        p = self.click(self.user,p,"8000")
        p = self.click(self.user,p,"Сохранить")
        saved = self.store.list("202")
        self.assertEqual(len(saved),1)
        self.assertEqual(self.store.list("101"),())
        original = self.last
        before = activity.recent(self.store,"202")
        self.store.close()
        self.store = Store(self.path)
        self.open_bots()
        self.assertIsNone(self.user.handle(original,self.now))
        self.assertEqual(activity.recent(self.store,"202"),before)
        p = self.click(self.admin,self.send(self.admin,"/start"),"📋 Подписки пользователя")
        p = self.click(self.admin,p,"Учебный спектакль · активна")
        self.assertIn("8000",p.text)
        self.assertEqual([b.label for b in p.buttons],["Назад","Главное меню"])
        p = self.click(self.admin,self.send(self.admin,"/start"),"📜 Журнал действий")
        self.assertIn("Создана подписка",p.text)
        self.send(self.user,"arbitrary-private-text")
        self.assertNotIn("arbitrary-private-text",json.dumps(activity.recent(self.store,"202")))
        self.assertEqual(self.store.list("202"),saved)
        self.assertIsNone(self.user.handle(Update(100,303,303,"private",text="/start"),self.now))

    def test_bounded_activity_and_invalid_roles(self):
        with patch("theatre_radar.activity.LIMIT",3):
            for _ in range(5):
                self.send(self.user,"/start")
            self.assertEqual(len(activity.recent(self.store,"202",3)),3)
        self.assertEqual(activity.recent(self.store,"101"),())
        for admin,recipient,actor in ((1,1,1),(1,2,3),(True,2,2)):
            with self.assertRaises(ValueError):
                RoleBot(self.store,self.targets,admin=admin,recipient=recipient,actor=actor)
        with self.assertRaises(ValueError):
            activity.record(self.store,"202",self.now,"raw-text")
