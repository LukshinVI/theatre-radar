import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from theatre_radar import sales_calendar as cal
from theatre_radar.bot_commands import Target
from theatre_radar.button_bot import ButtonBot, Update
from theatre_radar.storage import Store


class CalendarTests(unittest.TestCase):
    now = datetime(2026,12,5,tzinfo=timezone.utc)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"calendar.sqlite"
        self.store = Store(self.path)
        self.addCleanup(lambda:self.store.close())
        self.bot = ButtonBot(self.store,(Target("show","Спектакль","production_id","mock"),),101)
        self.counter = 0

    def send(self,text=None,callback=None,user=101):
        self.counter += 1
        self.last = Update(self.counter,user,user,"private",text,callback)
        return self.bot.handle(self.last,self.now)

    def click(self,p,label):
        return self.send(callback=next(b.data for b in p.buttons if b.label==label))

    def menu(self):
        return self.click(self.send("/start"),"📅 Календарь продаж")

    def add(self,date="15.12.2026 12:00",period="Январь 2027"):
        p = self.click(self.menu(),"Добавить начало продаж")
        p = self.click(p,"Спектакль")
        p = self.send(date)
        p = self.send(period)
        p = self.click(p,"Без ссылки")
        return self.click(p,"Сохранить объявление")

    def test_calendar_ui_persistence_edit_delete(self):
        p = self.add()
        self.assertIn("сохранено",p.text)
        original = self.last
        self.store.close()
        self.store = Store(self.path)
        self.bot = ButtonBot(self.store,(Target("show","Спектакль","production_id","mock"),),101)
        self.assertIsNone(self.bot.handle(original,self.now))
        p = self.menu()
        p = self.click(p,"15.12 12:00 · Спектакль")
        self.assertIn("вручную",p.text)
        self.assertIn("не подтверждает наличие",p.text)
        p = self.click(p,"Исправить")
        p = self.send("16.12.2026 13:30")
        p = self.send("Февраль 2027")
        p = self.send("https://www.maly.ru/news")
        p = self.click(p,"Сохранить объявление")
        row = cal.entries(self.store,"101")[0]
        self.assertEqual(row.revision,2)
        self.assertEqual(row.period,"Февраль 2027")
        self.assertEqual(row.url,"https://www.maly.ru/news")
        p = self.menu()
        p = self.click(p,"16.12 13:30 · Спектакль")
        p = self.click(p,"Удалить объявление")
        self.assertEqual(len(cal.entries(self.store,"101")),1)
        p = self.click(p,"Да, удалить")
        self.assertEqual(cal.entries(self.store,"101"),())
        self.assertIn("пуст",p.text)

    def test_invalid_inputs_and_stale_callbacks(self):
        p = self.click(self.menu(),"Добавить начало продаж")
        p = self.click(p,"Спектакль")
        for value in ("завтра","31.02.2027 12:00","05.12.2025 12:00"):
            self.assertIn("Некорректное",self.send(value).text)
        p = self.send("15.12.2026 12:00")
        self.assertIn("Некорректное",self.send("a\nb").text)
        p = self.send("Январь")
        self.assertIn("Некорректное",self.send("https://example.invalid").text)
        p = self.click(p,"Без ссылки")
        token = next(b.data for b in p.buttons if b.label=="Сохранить объявление")
        self.assertIsNone(self.send(callback=token,user=202))
        p = self.click(p,"Сохранить объявление")
        self.assertIn("устарело",self.send(callback=token).text)
        row = cal.entries(self.store,"101")[0]
        p = self.click(self.menu(),"15.12 12:00 · Спектакль")
        cal.edit(self.store,"101",row.id,row.revision,row.opens_at,"Изменено",None,self.now)
        p = self.click(p,"Исправить")
        self.assertIn("недоступно",p.text)

    def test_storage_constraints_and_isolation(self):
        date = cal.parse_date("15.12.2026 12:00")
        row = cal.create(self.store,"a","show","Show",date,"January",None,self.now)
        with self.assertRaises(cal.CalendarConflict):
            cal.create(self.store,"a","show","Show",date,"January",None,self.now)
        cal.create(self.store,"b","show","Show",date,"January",None,self.now)
        for owner, revision in (("b",1),("a",2)):
            with self.assertRaises(cal.CalendarConflict):
                cal.remove(self.store,owner,row.id,revision)
        self.assertEqual(cal.entries(self.store,"a"),(row,))
        with patch("theatre_radar.sales_calendar.MAX_RECORDS",1):
            with self.assertRaises(cal.CalendarConflict):
                cal.create(self.store,"a","other","Other",date,"January",None,self.now)
        for url in ("http://maly.ru","https://maly.ru@evil.invalid","https://maly.ru:443",
                    "https://maly.ru/?token=secret","https://maly.ru/#x","https://maly.ru\\evil"):
            with self.assertRaises(ValueError):
                cal.official_reference(url)
        with self.assertRaises(ValueError):
            cal.create(self.store,"a","show","Show",self.now+timedelta(days=731),"x",None,self.now)

    def test_pagination_and_past_label(self):
        for i in range(8):
            cal.create(self.store,"101","show","Спектакль",self.now+timedelta(days=i+1),"Январь",None,self.now)
        p = self.menu()
        p = self.click(p,"Далее ➡")
        self.assertEqual(len([b for b in p.buttons if "Спектакль" in b.label]),2)
        p = self.click(p,"⬅ Назад")
        self.assertEqual(len([b for b in p.buttons if "Спектакль" in b.label]),6)
        self.now += timedelta(days=10)
        p = self.menu()
        p = self.click(p,"06.12 03:00 · Спектакль")
        self.assertIn("Дата прошла",p.text)
