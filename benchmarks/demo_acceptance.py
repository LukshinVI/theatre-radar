"""Accelerated private demo acceptance, entirely offline, disk-backed SQLite.

The in-process transport models Telegram's offset acknowledgement and allows
an explicit rate-limit response. It is not a real network or host soak test.
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import resource
import tempfile
import time

from theatre_radar import sales_calendar as cal
from theatre_radar.bot_commands import Target
from theatre_radar.button_bot import ButtonBot
from theatre_radar.delivery import Outcome
from theatre_radar.demo_runner import DemoRunner
from theatre_radar.storage import Store
from theatre_radar.telegram import Reply


def require(condition):
    if not condition:
        raise RuntimeError("integrated demo invariant failed")


def reply(result, status=200):
    return Reply(status, json.dumps(result, ensure_ascii=False).encode("utf-8"))


class Emulator:
    """Bounded synthetic queue; no HTTP, tokens or retained message history."""

    def __init__(self):
        self.queue = []
        self.calls = 0
        self.sends = 0
        self.reminders = 0
        self.panel = None
        self.limit_next_reminder = False

    def __call__(self, method, params):
        self.calls += 1
        if method == "getUpdates":
            require(params["limit"] == 1 and params["timeout"] == 10)
            offset = params.get("offset")
            if offset is not None:
                self.queue = [x for x in self.queue if x["update_id"] >= offset]
            return reply({"ok": True, "result": self.queue[:1]})
        if method == "answerCallbackQuery":
            require(params["callback_query_id"] == "synthetic-callback")
            return reply({"ok": True, "result": True})
        require(method == "sendMessage" and params["chat_id"] == 101)
        require("parse_mode" not in params)
        require(params["link_preview_options"]["is_disabled"] is True)
        if params["text"].startswith("🔔 Напоминание"):
            require("Наличие билетов не проверено" in params["text"])
            if self.limit_next_reminder:
                self.limit_next_reminder = False
                return reply({"ok": False, "error_code": 429,
                              "parameters": {"retry_after": 120}}, 429)
            self.reminders += 1
        else:
            self.panel = params
        self.sends += 1
        return reply({"ok": True, "result": {"message_id": self.sends,
                      "chat": {"id": 101, "type": "private"}}})


class Scenario:
    def __init__(self, path):
        self.path = path
        self.now = datetime(2026, 12, 5, tzinfo=timezone.utc)
        self.targets = (Target("show", "Учебный спектакль", "production_id", "mock"),)
        self.transport = Emulator()
        self.identity = 0
        self.store = None
        self.restarts = 0
        self.open()

    def open(self):
        self.store = Store(self.path)
        self.runner = DemoRunner(ButtonBot(self.store, self.targets, 101), 123,
                                 self.transport, clock=lambda: self.now, batch_limit=1)

    def restart(self):
        self.store.close()
        self.store = None
        self.open()
        self.restarts += 1

    def update(self, *, text=None, data=None, sender=101):
        self.identity += 1
        user = {"id": sender, "is_bot": False}
        chat = {"id": sender, "type": "private"}
        if text is not None:
            content = {"message": {"from": user, "chat": chat, "text": text}}
        else:
            content = {"callback_query": {"id": "synthetic-callback", "from": user,
                       "message": {"chat": chat, "date": 123}, "data": data}}
        self.transport.queue.append({"update_id": self.identity, **content})
        self.runner_step()
        return self.transport.panel

    def runner_step(self):
        result = self.runner.step()
        require(all(r.outcome == Outcome.DELIVERED for r in result))
        return result

    def click(self, label):
        rows = self.transport.panel.get("reply_markup", {}).get("inline_keyboard", [])
        matches = [b["callback_data"] for row in rows for b in row if b["text"] == label]
        require(len(matches) == 1)
        return self.update(data=matches[0])

    def acceptance(self):
        self.update(text="/start")
        self.click("🎭 Добавить подписку")
        self.click("Учебный спектакль")
        self.click("2")
        self.click("8000")
        self.click("подтверждённое соседство")
        self.restart()
        self.click("Сохранить")
        saved = self.store.list("101")
        require(len(saved) == 1 and saved[0].tickets.quantity == 2
                and saved[0].tickets.max_price_kopecks == 800000
                and saved[0].tickets.adjacency == "confirmed")
        self.click("Главное меню")
        self.click("📅 Календарь продаж")
        self.click("Добавить начало продаж")
        self.click("Учебный спектакль")
        self.update(text="07.12.2026 03:00")
        self.update(text="Учебный период")
        self.click("Без ссылки")
        self.click("Сохранить объявление")
        self.click("Календарь продаж")
        self.click("07.12 03:00 · Учебный спектакль")
        self.click("Включить напоминания")
        sale = cal.entries(self.store, "101")[0]
        self.now = sale.opens_at-timedelta(days=1)
        self.transport.limit_next_reminder = True
        result = self.runner.step()
        require(len(result) == 1 and result[0].outcome == Outcome.RATE_LIMITED)
        self.restart()
        calls = self.transport.calls
        require(not self.runner.step() and self.transport.calls == calls)
        self.now += timedelta(seconds=120)
        require(len(self.runner_step()) == 1 and self.transport.reminders == 1)
        self.restart()
        require(not self.runner_step() and self.transport.reminders == 1)
        self.now = sale.opens_at-timedelta(minutes=15)
        require(len(self.runner_step()) == 1 and self.transport.reminders == 2)
        self.now = sale.opens_at+timedelta(seconds=1)
        require(not self.runner_step())
        before = self.transport.sends
        self.update(text="/start", sender=202)
        require(self.transport.sends == before)
        self.update(text="/start")
        panel = self.click("🧪 Демонстрация")
        require("ВСЕ ДАННЫЕ ВЫМЫШЛЕНЫ" in panel["text"])
        require(self.store.list("101") == saved and cal.entries(self.store,"101") == (sale,))
        for table in ("events", "outbox", "delivery"):
            require(self.store.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0)
        require(self.store.db.execute(
            "SELECT count(*) FROM sale_reminders WHERE phase='sent'").fetchone()[0] == 2)

    def bytes_on_disk(self):
        return sum(p.stat().st_size for p in self.path.parent.iterdir() if p.is_file())


def run(cycles):
    if type(cycles) is not int or not 1 <= cycles <= 10000:
        raise ValueError("unsupported cycle count")
    with tempfile.TemporaryDirectory() as tmp:
        scenario = Scenario(Path(tmp)/"demo.sqlite")
        start, cpu = time.monotonic(), time.process_time()
        try:
            scenario.acceptance()
            initial = scenario.bytes_on_disk()
            sampled_peak = initial
            for index in range(cycles):
                scenario.now += timedelta(seconds=1)
                scenario.update(text="/start")
                scenario.click("🧪 Демонстрация" if index % 20 == 0 else "📊 Состояние сервиса")
                if index % 100 == 99:
                    sampled_peak = max(sampled_peak, scenario.bytes_on_disk())
                    scenario.restart()
            require(scenario.transport.reminders == 2)
            require(len(scenario.store.list("101")) == 1)
            require(len(cal.entries(scenario.store, "101")) == 1)
            require(scenario.store.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok")
            require(not scenario.store.db.execute("PRAGMA foreign_key_check").fetchall())
            ledger = scenario.store.db.execute("SELECT count(*) FROM bot_updates").fetchone()[0]
            sampled_peak = max(sampled_peak, scenario.bytes_on_disk())
            result = {"cycles": cycles, "updates_submitted": scenario.identity,
                      "ledger_rows": ledger, "transport_calls": scenario.transport.calls,
                      "accepted_messages": scenario.transport.sends,
                      "accepted_reminders": scenario.transport.reminders,
                      "restarts": scenario.restarts, "initial_state_bytes": initial,
                      "sampled_peak_state_bytes": sampled_peak,
                      "wall_s": round(time.monotonic()-start, 4),
                      "cpu_s": round(time.process_time()-cpu, 4),
                      "rss_high_water_kib_linux": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
        finally:
            if scenario.store is not None:
                scenario.store.close()
        result["closed_state_bytes"] = scenario.bytes_on_disk()
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cycles", type=int, default=1000)
    args = parser.parse_args()
    print("DEMO_ACCEPTANCE " + json.dumps(run(args.cycles), sort_keys=True))
