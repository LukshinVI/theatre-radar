"""Offline acceptance of command -> durable matching -> one notification intent."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from theatre_radar.bot_commands import CommandBot, Message, Target
from theatre_radar.catalog import Performance, Production, Credit
from theatre_radar.event_state import apply_observation, pending, acknowledge
from theatre_radar.geometry import Layout, Position, build_graph
from theatre_radar.inventory import Observation, Seat, Snapshot, Status
from theatre_radar.storage import Store


class MVPFlowTests(unittest.TestCase):
    def test_return_price_edit_and_restart(self):
        now = datetime(2026, 12, 5, tzinfo=timezone.utc)
        prod = Production("test-anna", "test-theatre", "test-work", "Test performance",
                          (Credit("test-person", "director"),), "drama", "city")
        show = Performance("mock", "event1", prod.id, now+timedelta(days=1))
        graph = build_graph(Layout((*show.key, "layout1"),
                            (Position("1", "stalls", "1", 1, 0, 0),
                             Position("2", "stalls", "1", 2, 1, 0)),
                            True, True, 1, (("1", "2"),)))
        targets = (Target("anna", "Анна Каренина", "production_id", prod.id),
                   Target("director", "Режиссёр", "person_id", "test-person", "director"))

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"mvp.db"
            store = Store(path)
            try:
                bot = CommandBot(store, targets, frozenset({101,202}))
                def send(text, user=101, seconds=0):
                    return bot.handle(Message(user,user,"private",text), now+timedelta(seconds=seconds))

                def observe(seconds, free, price, failure=None):
                    stamp = now+timedelta(seconds=seconds)
                    seats = tuple(Seat(i, "free" if free else "sold", price) for i in ("1","2"))
                    obs = Observation(Snapshot(*show.key, stamp, seats, True, True, True, failure),
                                      "layout1")
                    self.assertTrue(apply_observation(store, prod, show, obs, stamp, graph=graph))
                    return pending(store, stamp)

                self.assertIn("создана", send("/add anna 2 8000 confirmed"))
                self.assertIn("создана", send("/add director 2 8000 confirmed"))
                self.assertIn("создана", send("/add anna 2 5000 confirmed",202))
                self.assertEqual(observe(0,False,700000), ())
                notices = observe(1,True,700000)
                self.assertEqual(len(notices),1)
                self.assertEqual(notices[0].owner,"101")
                self.assertEqual(len(notices[0].payload["option"]["subscriptions"]),2)
                self.assertEqual(notices[0].payload["option"]["seats"],["1","2"])
                self.assertTrue(acknowledge(store,notices[0],now+timedelta(seconds=1)))
                self.assertEqual(observe(2,True,700000), ())
                self.assertEqual(observe(3,True,900000), ())
                sub = next(s for s in store.list("101") if s.selector.production_id)
                self.assertIn("обновлена", send(f"/edit {sub.selector.id} 1 2 15000 confirmed",seconds=4))
                self.assertEqual(len(pending(store,now+timedelta(seconds=4))),1)
                self.assertEqual(observe(5,True,900000,Status.ERROR), ())
            finally:
                store.close()

            store = Store(path)
            try:
                self.assertEqual(pending(store,now+timedelta(seconds=5)),())
                self.assertEqual(len(observe(6,True,900000)),1)
                self.assertEqual(len(store.list("101")),2)
                self.assertEqual(len(store.list("202")),1)
            finally:
                store.close()
