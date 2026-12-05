import unittest
from datetime import datetime, timezone

from theatre_radar.bot_commands import CommandBot, Message, Target
from theatre_radar.storage import Store


class BotTests(unittest.TestCase):
    now = datetime(2026, 12, 5, tzinfo=timezone.utc)

    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.targets = (Target("anna", "Анна Каренина", "production_id", "maly-anna"),
                        Target("director", "Режиссёр", "person_id", "person-1", "director"))
        self.bot = CommandBot(self.store, self.targets, frozenset({101, 202}))

    def send(self, command, user=101):
        return self.bot.handle(Message(user, user, "private", command), self.now)

    def test_create_list_and_independent_budget(self):
        self.assertIn("Тестовый", self.send("/start"))
        self.assertIn("Анна Каренина", self.send("/catalog"))
        self.assertIn("нет подписок", self.send("/list"))
        self.assertIn("создана", self.send("/add director 2 8000 inferred"))
        self.assertIn("создана", self.send("/add anna 2 15000 confirmed"))
        rows = self.store.list("101")
        broad = next(s for s in rows if s.selector.person_id)
        self.assertEqual(broad.tickets.max_price_kopecks, 800000)
        self.assertIn("15000.00", self.send("/list"))
        self.assertIn("нет подписок", self.send("/list 2"))
        self.assertIn("нет подписок", self.send("/list", 202))
        self.assertIn("обновлена", self.send(f"/edit {broad.selector.id} 1 1 0 any"))
        broad = next(s for s in self.store.list("101") if s.selector.person_id)
        self.assertIsNone(broad.tickets.max_price_kopecks)
        self.assertEqual(broad.tickets.quantity, 1)
        self.assertEqual(next(s for s in self.store.list("101") if s.selector.production_id)
                         .tickets.max_price_kopecks, 1500000)

    def test_pause_resume_delete_and_stale_cross_owner(self):
        self.send("/add anna 2 8000 inferred")
        key = self.store.list("101")[0].selector.id
        self.assertIn("недоступна", self.send(f"/pause {key} 1", 202))
        self.assertIn("на паузе", self.send(f"/pause {key} 1"))
        self.assertIn("недоступна", self.send(f"/resume {key} 1"))
        self.assertIn("активна", self.send(f"/resume {key} 2"))
        self.assertIn("удалена", self.send(f"/delete {key} 3"))
        self.assertEqual(self.store.list("101"), ())
        self.assertIn("недоступна", self.send(f"/delete {key} 3"))

    def test_untrusted_or_invalid_messages(self):
        for message in (None, Message(303,303,"private","/add anna 1 0 any"),
                        Message(101,202,"private","/list"), Message(101,101,"group","/list"),
                        Message(True,True,"private","/list")):
            self.assertIsNone(self.bot.handle(message, self.now))
        for command in ("/add anna 3 8000 confirmed", "/add anna 0 0 any",
                        "/add anna 1 -1 any", "/add anna 1 9999999999999 any",
                        "/add anna 1 1 invalid", "/edit fake 1 1 0 any",
                        "/list 0", "x"*1001):
            self.assertIn("Некоррект", self.send(command))
        self.assertIn("Цель не найдена", self.send("/add bad 1 0 any"))
        self.assertEqual(self.store.list("101"), ())
        self.assertIn("Тестовый", self.send(" "))
        with self.assertRaises(ValueError):
            CommandBot(self.store, self.targets, frozenset({False}))
        with self.assertRaises(ValueError):
            CommandBot(self.store, self.targets*2, frozenset({101}))
        with self.assertRaises(ValueError):
            Target("a", "label", "bad", "x")
