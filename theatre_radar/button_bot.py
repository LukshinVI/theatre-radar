"""Offline, single-user button workflow. No Telegram/network transport."""
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

from theatre_radar.bot_commands import ADJACENCY, Target, _line, _positive
from theatre_radar.matching import TicketFilter
from theatre_radar.source_access import state
from theatre_radar.storage import Conflict, Store

PAGE = 6
SESSION_AGE = timedelta(minutes=30)
UPDATE_LIMIT = 100_000


@dataclass(frozen=True)
class Update:
    """Trusted projection; a future transport must authenticate it."""
    id: int
    sender: int
    chat: int
    chat_type: str
    text: str | None = None
    callback: str | None = None


@dataclass(frozen=True)
class Button:
    label: str
    data: str


@dataclass(frozen=True)
class Panel:
    text: str
    buttons: tuple[Button, ...] = ()


def _time(now):
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("timezone-aware time required")
    return now.astimezone(timezone.utc)


class ButtonBot:
    """Persist one screen, its opaque actions, and processed update IDs per owner."""

    def __init__(self, store: Store, targets: tuple[Target, ...], owner: int):
        if type(owner) is not int or not 1 <= owner < 2**63:
            raise ValueError("invalid owner")
        if (len(targets) > 100 or not all(isinstance(t, Target) for t in targets)
                or len({t.id for t in targets}) != len(targets)):
            raise ValueError("invalid targets")
        self.store = store
        self.targets = {t.id: t for t in targets}
        self.owner = owner

    def _render(self, now, text, choices, draft=None, step=None):
        buttons = tuple(Button(label, uuid4().hex) for label, _ in choices)
        data = {"draft": draft or {}, "step": step,
                "choices": {b.data: action for b, (_, action) in zip(buttons, choices)}}
        self.store.db.execute(
            """INSERT INTO bot_sessions VALUES (?,?,?)
               ON CONFLICT(owner) DO UPDATE SET expires=excluded.expires,payload=excluded.payload""",
            (str(self.owner), (now+SESSION_AGE).isoformat(),
             json.dumps(data, ensure_ascii=False, separators=(",", ":"))))
        return Panel(text, buttons)

    def _menu(self, now):
        return self._render(now, "Theatre Radar · тестовый режим\nРеальные запросы и уведомления отключены.",
                            [("🎭 Добавить подписку", ["targets", 0]),
                             ("📋 Мои подписки", ["list", 0]),
                             ("🎟 Найденные билеты", ["found"]),
                             ("📊 Состояние сервиса", ["status"])])

    def _page(self, now, action, page):
        if action == "targets":
            values = list(self.targets.values())
            choices = [(t.label, ["pick", t.id]) for t in values[page*PAGE:(page+1)*PAGE]]
            title = "Выберите спектакль, театр или режиссёра."
        else:
            values = self.store.list(str(self.owner))
            choices = [(_line(s, self.targets.values()).splitlines()[0],
                        ["sub", s.selector.id, s.revision])
                       for s in values[page*PAGE:(page+1)*PAGE]]
            title = "Мои подписки"
        if not choices:
            title += "\nСписок пуст."
        if page:
            choices.append(("⬅ Назад", [action, page-1]))
        if (page+1)*PAGE < len(values):
            choices.append(("Далее ➡", [action, page+1]))
        return self._render(now, title, choices + [("Главное меню", ["menu"])])

    def _saved(self, identity, revision):
        item = next((s for s in self.store.list(str(self.owner))
                     if s.selector.id == identity and s.revision == revision), None)
        if item is None:
            raise Conflict("stale subscription")
        return item

    def _quantity(self, now, draft):
        return self._render(now, "Сколько билетов? Выберите число или введите от 1 до 100.",
                            [(str(n), ["qty", str(n)]) for n in (1, 2, 3, 4)]
                            + [("Отмена", ["menu"])], draft, "qty")

    def _confirm(self, now, draft):
        price = f'{draft["budget"]} ₽/билет' if draft["budget"] else "Без лимита"
        return self._render(now, f'{draft["label"]}\nБилетов: {draft["qty"]}\n'
                            f'{price}\n{ADJACENCY[draft["adjacency"]]}',
                            [("Сохранить", ["save"]), ("Отмена", ["menu"])], draft)

    def _action(self, now, action, draft):
        cmd, *args = action
        owner = str(self.owner)
        if cmd == "menu":
            return self._menu(now)
        if cmd in ("targets", "list"):
            return self._page(now, cmd, args[0])
        if cmd == "pick":
            target = self.targets[args[0]]
            return self._quantity(now, {"target": target.id, "label": target.label})
        if cmd == "qty":
            draft["qty"] = _positive(args[0], 100)
            return self._render(now, "Максимальная цена одного билета, в рублях. 0 — без лимита.",
                                [(str(p), ["budget", str(p)]) for p in (3000, 5000, 8000, 15000)]
                                + [("Без лимита", ["budget", "0"]), ("Отмена", ["menu"])],
                                draft, "budget")
        if cmd == "budget":
            draft["budget"] = 0 if args[0] == "0" else _positive(args[0], 10_000_000)
            if draft["qty"] != 2:
                draft["adjacency"] = "any"
                return self._confirm(now, draft)
            return self._render(now, "Нужно ли, чтобы места были рядом?",
                                [(label, ["adj", key]) for key, label in ADJACENCY.items()]
                                + [("Отмена", ["menu"])], draft)
        if cmd == "adj":
            draft["adjacency"] = args[0]
            return self._confirm(now, draft)
        if cmd == "save":
            if "id" in draft:
                saved = self._saved(draft["id"], draft["rev"])
                tickets = replace(saved.tickets, quantity=draft["qty"],
                                  max_price_kopecks=draft["budget"]*100 or None,
                                  adjacency=draft["adjacency"])
                self.store.edit(owner, saved.revision, saved.selector, tickets, now=now)
            else:
                target = self.targets[draft["target"]]
                self.store.create(owner, target.selector(uuid4().hex),
                                  TicketFilter(draft["qty"], draft["budget"]*100 or None,
                                               draft["adjacency"]), now=now)
            return self._render(now, "Подписка сохранена.",
                                [("Мои подписки", ["list", 0]), ("Главное меню", ["menu"])])
        if cmd in ("sub", "edit", "toggle", "delete", "confirm_delete"):
            saved = self._saved(*args)
            identity, revision = saved.selector.id, saved.revision
            if cmd == "sub":
                return self._render(now, _line(saved, self.targets.values()),
                                    [("Изменить условия", ["edit", identity, revision]),
                                     ("Приостановить" if saved.selector.enabled else "Возобновить",
                                      ["toggle", identity, revision]),
                                     ("Удалить", ["delete", identity, revision]),
                                     ("Назад", ["list", 0])])
            if cmd == "edit":
                return self._quantity(now, {"id": identity, "rev": revision,
                                            "label": _line(saved, self.targets.values()).splitlines()[0]})
            if cmd == "toggle":
                self.store.edit(owner, revision, replace(saved.selector, enabled=not saved.selector.enabled),
                                saved.tickets, now=now)
                return self._page(now, "list", 0)
            if cmd == "delete":
                return self._render(now, "Удалить подписку?",
                                    [("Да, удалить", ["confirm_delete", identity, revision]),
                                     ("Отмена", ["sub", identity, revision])])
            self.store.delete(owner, identity, revision, now=now)
            return self._page(now, "list", 0)
        if cmd == "found":
            text = "Реальный мониторинг отключён. Подтверждённых билетов нет."
        elif cmd == "status":
            labels = {"maly-ubs": "Малый театр", "mos-widget": "Мосбилет",
                      "vakhtangov": "Вахтанговский театр", "bolshoi": "Большой театр",
                      "ticketland": "Ticketland", "afisha": "Афиша", "yandex": "Яндекс Афиша"}
            text = "Тестовый режим. Источники:\n" + "\n".join(
                f"{label}: {('ожидаем разрешения' if state(key).value == 'awaiting_permission' else 'отключён')}"
                for key, label in labels.items())
        else:
            raise ValueError("invalid action")
        return self._render(now, text, [("Главное меню", ["menu"])])

    def handle(self, update: Update, now: datetime) -> Panel | None:
        if (not isinstance(update, Update) or type(update.sender) is not int
                or type(update.chat) is not int or update.sender != self.owner
                or update.chat != self.owner or update.chat_type != "private"
                or type(update.id) is not int or not 0 <= update.id < 2**63):
            return None
        if ((update.text is None) == (update.callback is None)
                or (update.text is not None and
                    (not isinstance(update.text, str) or len(update.text) > 1000))
                or (update.callback is not None and
                    (not isinstance(update.callback, str) or len(update.callback) != 32))):
            return None
        now, owner = _time(now), str(self.owner)
        db = self.store.db
        with self.store.transaction():
            if db.execute("SELECT 1 FROM bot_updates WHERE owner=? AND id=?",
                          (owner, update.id)).fetchone():
                return None
            if db.execute("SELECT count(*) FROM bot_updates WHERE owner=?", (owner,)).fetchone()[0] >= UPDATE_LIMIT:
                raise RuntimeError("update ledger limit reached")
            db.execute("INSERT INTO bot_updates VALUES (?,?)", (owner, update.id))
            if update.text in ("/start", "/menu"):
                return self._menu(now)
            row = db.execute("SELECT expires,payload FROM bot_sessions WHERE owner=?", (owner,)).fetchone()
            if row is None or not now < datetime.fromisoformat(row[0]):
                return Panel("Сессия истекла. Нажмите /start.")
            session = json.loads(row[1])
            if update.callback is not None:
                action = session["choices"].get(update.callback)
            elif session["step"] in ("qty", "budget"):
                action = [session["step"], update.text.strip()]
            else:
                action = None
            if action is None:
                return Panel("Действие устарело или недоступно. Нажмите /start.")
            try:
                # A nested savepoint rolls back mutation and render together.
                with self.store.transaction():
                    return self._action(now, action, session["draft"])
            except (ValueError, KeyError):
                return Panel("Некорректное значение. Попробуйте ещё раз или нажмите /start.")
            except Conflict:
                return self._render(now, "Подписка изменилась или недоступна.",
                                    [("Мои подписки", ["list", 0]), ("Главное меню", ["menu"])])
