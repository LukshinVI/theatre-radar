import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from theatre_radar.bot_commands import Target
from theatre_radar.button_bot import ButtonBot, Update
from theatre_radar.storage import Store


class ButtonBotTests(unittest.TestCase):
    now = datetime(2026, 12, 5, tzinfo=timezone.utc)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"ui.db"
        self.store = Store(self.path)
        self.addCleanup(lambda: self.store.close())
        self.targets = (Target("anna", "Анна Каренина", "production_id", "mock-anna"),
                        Target("director", "Режиссёр", "person_id", "mock-person", "director"))
        self.bot = ButtonBot(self.store, self.targets, 101)
        self.counter = 0

    def send(self, text=None, callback=None, now=None):
        self.counter += 1
        self.last = Update(self.counter, 101, 101, "private", text, callback)
        return self.bot.handle(self.last, now or self.now)

    def click(self, panel, label):
        button = next(b for b in panel.buttons if b.label == label)
        self.assertLessEqual(len(button.data.encode()), 64)
        return self.send(callback=button.data)

    def draft(self, quantity="2", budget="8000"):
        p = self.click(self.send("/start"), "🎭 Добавить подписку")
        p = self.click(p, "Анна Каренина")
        p = self.click(p, quantity)
        p = self.click(p, budget)
        if quantity == "2":
            p = self.click(p, "предполагаемое соседство")
        return p

    def test_create_and_replay_after_restart(self):
        p = self.draft()
        confirm = next(b.data for b in p.buttons if b.label == "Сохранить")
        p = self.click(p, "Сохранить")
        self.assertIn("сохранена", p.text)
        original = self.last
        self.store.close()
        self.store = Store(self.path)
        self.bot = ButtonBot(self.store, self.targets, 101)
        self.assertIsNone(self.bot.handle(original, self.now))
        self.assertIn("устарело", self.send(callback=confirm).text)
        saved = self.store.list("101")
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].tickets.quantity, 2)
        self.assertEqual(saved[0].tickets.max_price_kopecks, 800000)
        self.assertEqual(saved[0].tickets.adjacency, "inferred")
        self.assertIn("Мои подписки", self.click(p, "Мои подписки").text)

    def test_edit_toggle_delete(self):
        p = self.click(self.draft("1", "3000"), "Сохранить")
        p = self.click(p, "Мои подписки")
        p = self.click(p, "Анна Каренина · активна")
        p = self.click(p, "Приостановить")
        p = self.click(p, "Анна Каренина · на паузе")
        p = self.click(p, "Возобновить")
        p = self.click(p, "Анна Каренина · активна")
        p = self.click(p, "Изменить условия")
        p = self.send("3")
        p = self.send("12345")
        p = self.click(p, "Сохранить")
        saved = self.store.list("101")[0]
        self.assertEqual(saved.tickets.quantity, 3)
        self.assertEqual(saved.tickets.max_price_kopecks, 1234500)
        self.assertTrue(saved.selector.enabled)
        p = self.click(p, "Мои подписки")
        p = self.click(p, "Анна Каренина · активна")
        p = self.click(p, "Удалить")
        self.assertEqual(len(self.store.list("101")), 1)
        p = self.click(p, "Отмена")
        p = self.click(p, "Удалить")
        p = self.click(p, "Да, удалить")
        self.assertEqual(self.store.list("101"), ())
        self.assertIn("Список пуст", p.text)

    def test_auth_expiry_invalid_input_and_old_screen(self):
        start = self.send("/start")
        callback = start.buttons[0].data
        for bad in (None, Update(100, 202, 202, "private", callback=callback),
                    Update(100, 101, 202, "private", callback=callback),
                    Update(100, 101, 101, "group", callback=callback),
                    Update(True, 101, 101, "private", text="/start"),
                    Update(100, True, 101, "private", text="/start"),
                    Update(100, 101, 101, "private", text="/start", callback=callback),
                    Update(100, 101, 101, "private", callback="x")):
            self.assertIsNone(self.bot.handle(bad, self.now))
        self.assertIn("истекла", self.send(callback=callback, now=self.now+timedelta(minutes=30)).text)
        p = self.send("/start")
        self.assertIn("устарело", self.send(callback=callback).text)
        p = self.click(p, "🎭 Добавить подписку")
        p = self.click(p, "Анна Каренина")
        self.assertIn("Некорректное", self.send("0").text)
        p = self.send("2")
        self.assertIn("Некорректное", self.send("-1").text)
        p = self.click(p, "Без лимита")
        p = self.click(p, "подтверждённое соседство")
        p = self.click(p, "Сохранить")
        self.assertIsNone(self.store.list("101")[0].tickets.max_price_kopecks)
        self.assertIn("сохранена", p.text)

    def test_stale_revision_and_atomic_rollback(self):
        p = self.draft()
        button = next(b.data for b in p.buttons if b.label == "Сохранить")
        original = self.bot._render
        with patch.object(self.bot, "_render", side_effect=RuntimeError("test")):
            with self.assertRaises(RuntimeError):
                self.send(callback=button)
        failed = self.last
        self.assertEqual(self.store.list("101"), ())
        self.assertEqual(self.bot._render, original)
        p = self.bot.handle(failed, self.now)
        self.assertIn("сохранена", p.text)
        p = self.click(p, "Мои подписки")
        p = self.click(p, "Анна Каренина · активна")
        saved = self.store.list("101")[0]
        self.store.edit("101", saved.revision, replace(saved.selector, enabled=False),
                        saved.tickets, now=self.now)
        p = self.click(p, "Приостановить")
        self.assertIn("изменилась", p.text)
        self.assertFalse(self.store.list("101")[0].selector.enabled)

    def test_status_and_pagination(self):
        p = self.click(self.send("/start"), "📊 Состояние сервиса")
        self.assertIn("ожидаем разрешения", p.text)
        p = self.click(p, "Главное меню")
        p = self.click(p, "🎟 Найденные билеты")
        self.assertIn("отключён", p.text)
        self.bot = ButtonBot(self.store, tuple(Target(f"t{i}", f"Target {i}", "work_id", f"w{i}")
                                              for i in range(8)), 101)
        p = self.click(self.send("/start"), "🎭 Добавить подписку")
        p = self.click(p, "Далее ➡")
        self.assertIn("Target 7", [b.label for b in p.buttons])
        p = self.click(p, "⬅ Назад")
        self.assertIn("Target 0", [b.label for b in p.buttons])

    def test_session_survives_restart_before_confirmation(self):
        p = self.draft()
        self.store.close()
        self.store = Store(self.path)
        self.bot = ButtonBot(self.store, self.targets, 101)
        self.assertIn("сохранена", self.click(p, "Сохранить").text)
        self.assertEqual(len(self.store.list("101")), 1)
