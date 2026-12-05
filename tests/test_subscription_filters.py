import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from theatre_radar import subscription_filters as filters
from theatre_radar.bot_commands import Target
from theatre_radar.button_bot import ButtonBot, Update
from theatre_radar.catalog import Performance, Production
from theatre_radar.geometry import Graph
from theatre_radar.inventory import Observation, Seat, Snapshot
from theatre_radar.matching import find_options
from theatre_radar.storage import Store


class FilterTests(unittest.TestCase):
    now = datetime(2026,12,5,tzinfo=timezone.utc)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"filters.sqlite"
        self.store = Store(self.path)
        self.addCleanup(lambda:self.store.close())
        self.targets = (Target("show","Спектакль","production_id","mock"),
                        Target("city","Москва","city","moscow"))
        self.bot = ButtonBot(self.store,self.targets,101)
        self.counter = 0

    def send(self,text=None,callback=None):
        self.counter += 1
        return self.bot.handle(Update(self.counter,101,101,"private",text,callback),self.now)

    def click(self,p,label):
        return self.send(callback=next(b.data for b in p.buttons if b.label==label))

    def draft(self,target="Спектакль"):
        p = self.click(self.send("/start"),"🎭 Добавить подписку")
        p = self.click(p,target)
        p = self.click(p,"1")
        return self.click(p,"8000")

    def test_create_filters_and_synthetic_match(self):
        p = self.click(self.draft(),"Дополнительные фильтры")
        p = self.click(p,"Даты")
        self.assertIn("Некорректное",self.send("31.02.2027").text)
        p = self.send("09.01.2027 - 10.01.2027")
        p = self.click(p,"Дни недели")
        p = self.click(p,"Выходные")
        p = self.click(p,"Город")
        p = self.click(p,"Москва")
        p = self.click(p,"Секторы")
        self.assertIn("Некорректное",self.send("a;a").text)
        p = self.send("stalls; box")
        p = self.click(p,"К подтверждению")
        self.assertIn("09.01.2027 — 10.01.2027",p.text)
        self.assertIn("moscow",p.text)
        self.store.close()
        self.store = Store(self.path)
        self.bot = ButtonBot(self.store,self.targets,101)
        self.assertIn("сохранена",self.click(p,"Сохранить").text)
        saved = self.store.list("101")[0]
        self.assertEqual(saved.selector.city,"moscow")
        self.assertEqual(saved.selector.weekdays,frozenset({5,6}))
        self.assertEqual(saved.tickets.sectors,frozenset({"stalls","box"}))
        prod = Production("mock","theatre","work","Demo",city="moscow")
        event = Performance("mock","1","mock",datetime(2027,1,10,20,tzinfo=timezone.utc))
        self.assertTrue(saved.selector.matches(prod,event,self.now))
        self.assertFalse(saved.selector.matches(prod,replace(event,city="other"),self.now))
        self.assertFalse(saved.selector.matches(prod,replace(event,starts_at=datetime(2027,1,10,21,tzinfo=timezone.utc)),self.now))
        obs = Observation(Snapshot("mock","1",self.now,(Seat("a","free",700000),
                           Seat("b","free",600000)),True,True,True,None),"v1")
        graph = Graph(("mock","1","v1"),frozenset({"a","b"}),(),(("a","stalls"),("b","balcony")))
        self.assertEqual(find_options(obs,event.key,saved.tickets,self.now,graph=graph).groups,(("a",),))
        self.assertEqual(find_options(obs,event.key,saved.tickets,self.now).groups,())

    def test_edit_preserves_then_clear_and_stale(self):
        p = self.click(self.draft(),"Дополнительные фильтры")
        p = self.click(p,"Город")
        p = self.send("moscow")
        p = self.click(p,"Секторы")
        p = self.send("stalls")
        p = self.click(p,"К подтверждению")
        p = self.click(p,"Сохранить")
        p = self.click(p,"Мои подписки")
        p = self.click(p,"Спектакль · активна")
        self.assertIn("stalls",p.text)
        p = self.click(p,"Изменить условия")
        p = self.click(p,"1")
        p = self.click(p,"3000")
        p = self.click(p,"Сохранить")
        saved = self.store.list("101")[0]
        self.assertEqual(saved.selector.city,"moscow")
        self.assertEqual(saved.tickets.sectors,frozenset({"stalls"}))
        p = self.click(p,"Мои подписки")
        p = self.click(p,"Спектакль · активна")
        p = self.click(p,"Изменить фильтры")
        p = self.click(p,"Город")
        p = self.click(p,"Любой город")
        p = self.click(p,"Секторы")
        p = self.click(p,"Любые секторы")
        p = self.click(p,"К подтверждению")
        p = self.click(p,"Сохранить")
        saved = self.store.list("101")[0]
        self.assertIsNone(saved.selector.city)
        self.assertIsNone(saved.tickets.sectors)
        p = self.click(p,"Мои подписки")
        p = self.click(p,"Спектакль · активна")
        p = self.click(p,"Изменить фильтры")
        p = self.click(p,"К подтверждению")
        self.store.edit("101",saved.revision,replace(saved.selector,enabled=False),saved.tickets,now=self.now)
        self.assertIn("изменилась",self.click(p,"Сохранить").text)

    def test_primary_city_and_custom_days(self):
        p = self.click(self.draft("Москва"),"Дополнительные фильтры")
        self.assertNotIn("Город",[b.label for b in p.buttons])
        p = self.click(p,"Дни недели")
        self.assertIn("Некорректное",self.send("8").text)
        p = self.send("1 3 5")
        p = self.click(p,"К подтверждению")
        p = self.click(p,"Сохранить")
        saved = self.store.list("101")[0]
        self.assertEqual(saved.selector.city,"moscow")
        self.assertEqual(saved.selector.weekdays,frozenset({0,2,4}))
        self.assertIsNone(filters.weekdays("1 2 3 4 5 6 7"))
        with self.assertRaises(ValueError):
            filters.date_window("10.01.2027 - 09.01.2027")
        with self.assertRaises(ValueError):
            filters.weekdays("1 1")
