"""Offline, single-user button workflow. No Telegram/network transport."""
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

from theatre_radar import sales_calendar as cal, sales_reminders as rem
from theatre_radar import subscription_filters as extra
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
        self.calendar_owner = str(owner)
        self.calendar_write = True
        self.calendar_remind = True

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
        return self._render(now, "Theatre Radar · тестовый режим\nМониторинг билетов отключён. Календарь и ручные напоминания доступны.",
                            [("🎭 Добавить подписку", ["targets", 0]),
                             ("📋 Мои подписки", ["list", 0]),
                             ("📅 Календарь продаж", ["sales", 0]),
                             ("🎟 Найденные билеты", ["found"]),
                             ("🧪 Демонстрация", ["ticket_demo"]),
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

    def _base(self, draft):
        if "id" in draft:
            saved = self._saved(draft["id"], draft["rev"])
            return saved.selector, saved.tickets
        return self.targets[draft["target"]].selector("draft"), None

    def _filters(self, draft):
        selector, tickets = self._base(draft)
        if "filters" not in draft:
            draft["filters"] = extra.snapshot(selector, tickets)
        return draft["filters"]

    def _confirm(self, now, draft):
        price = f'{draft["budget"]} ₽/билет' if draft["budget"] else "Без лимита"
        if draft.get("preserve_tickets"):
            _, tickets = self._base(draft)
            if tickets.max_price_kopecks is not None:
                price = f"{tickets.max_price_kopecks//100}.{tickets.max_price_kopecks%100:02d} ₽/билет"
        return self._render(now, f'{draft["label"]}\nБилетов: {draft["qty"]}\n'
                            f'{price}\n{ADJACENCY[draft["adjacency"]]}\n'
                            + extra.describe(self._filters(draft)),
                            [("Дополнительные фильтры", ["filters"]),
                             ("Сохранить", ["save"]), ("Отмена", ["menu"])], draft)

    def _filter_menu(self, now, draft):
        selector, _ = self._base(draft)
        values = self._filters(draft)
        choices = [("Даты", ["filter_dates"]), ("Дни недели", ["filter_days"])]
        if not extra.city_locked(selector):
            choices.append(("Город", ["filter_city"]))
        choices += [("Секторы", ["filter_sectors"]), ("К подтверждению", ["confirm"]),
                    ("Отмена", ["menu"])]
        return self._render(now, "Дополнительные фильтры\n"+extra.describe(values), choices, draft)

    def _filter_action(self, now, cmd, args, draft):
        values = self._filters(draft)
        back = [("Назад", ["filters"])]
        if cmd == "filter_dates":
            return self._render(now, "Введите дату ДД.ММ.ГГГГ или диапазон ДД.ММ.ГГГГ - ДД.ММ.ГГГГ (МСК).",
                                [("Любые даты", ["set_dates", None])]+back, draft, "set_dates")
        if cmd == "filter_days":
            return self._render(now, "Дни недели по местному времени спектакля. Можно ввести номера 1–7 через пробел.",
                                [("Любые дни", ["set_days", None]), ("Будни", ["set_days", "1 2 3 4 5"]),
                                 ("Выходные", ["set_days", "6 7"])]+back, draft, "set_days")
        if cmd == "filter_city":
            cities = [(t.label, ["set_city", t.value]) for t in self.targets.values() if t.field == "city"][:10]
            return self._render(now, "Выберите город или введите точный идентификатор каталога.",
                                cities+[("Любой город", ["set_city", None])]+back, draft, "set_city")
        if cmd == "filter_sectors":
            return self._render(now, "Введите точные идентификаторы секторов через ; (до 8). "
                                "Соответствие реальным схемам пока не проверено.",
                                [("Любые секторы", ["set_sectors", None])]+back, draft, "set_sectors")
        if cmd == "set_dates":
            values["dates"] = extra.date_window(args[0]) if args[0] is not None else [None,None]
        elif cmd == "set_days":
            values["days"] = extra.weekdays(args[0]) if args[0] is not None else None
        elif cmd == "set_city":
            selector, _ = self._base(draft)
            if extra.city_locked(selector):
                raise ValueError("primary city selector")
            values["city"] = extra.identifier(args[0]) if args[0] is not None else None
        elif cmd == "set_sectors":
            values["sectors"] = extra.sectors(args[0]) if args[0] is not None else None
        else:
            raise ValueError("invalid filter action")
        return self._filter_menu(now, draft)

    def _calendar(self, now, page):
        values = cal.entries(self.store, self.calendar_owner)
        choices = [(s.opens_at.strftime("%d.%m %H:%M") + " · " + s.label,
                    ["sale_view", s.id, s.revision])
                   for s in values[page*PAGE:(page+1)*PAGE]]
        if page:
            choices.append(("⬅ Назад", ["sales", page-1]))
        if (page+1)*PAGE < len(values):
            choices.append(("Далее ➡", ["sales", page+1]))
        if self.calendar_write:
            choices.append(("Добавить начало продаж", ["sale_targets", 0]))
        return self._render(now, "Календарь продаж · МСК\nРучные объявления, не наличие билетов."
                            + ("\nКалендарь пуст." if not values else ""),
                            choices + [("Главное меню", ["menu"])])

    def _sale_date(self, now, draft):
        return self._render(now, "Введите дату и время открытия продаж в МСК:\nДД.ММ.ГГГГ ЧЧ:ММ",
                            [("Отмена", ["sales", 0])], draft, "sale_date")

    def _sale_detail(self, now, sale):
        elapsed = "\nДата прошла; статус продаж неизвестен." if sale.opens_at <= now else ""
        reminder_buttons = []
        if self.calendar_remind and sale.opens_at > now:
            active = rem.active(self.store, str(self.owner), sale.id, sale.revision, calendar_owner=self.calendar_owner)
            if active or rem.can_enable(self.store, str(self.owner), sale, now, calendar_owner=self.calendar_owner):
                reminder_buttons = [("Отключить напоминания" if active else "Включить напоминания",
                                     ["sale_remind", sale.id, sale.revision])]
        edit_buttons = [("Исправить", ["sale_edit", sale.id, sale.revision]),
                        ("Удалить объявление", ["sale_delete", sale.id, sale.revision])] if self.calendar_write else []
        return self._render(now, f"{sale.label}\nНачало продаж: {sale.opens_at:%d.%m.%Y %H:%M} МСК\n"
                            f"{sale.period}\nИсточник: внесено вручную; не подтверждает наличие билетов."
                            + elapsed + ("\n"+sale.url if sale.url else ""),
                            reminder_buttons + edit_buttons + [("Назад", ["sales", 0])])

    def _sale_action(self, now, cmd, args, draft):
        if cmd == "sale_remind":
            if not self.calendar_remind:
                raise ValueError("role denied")
        elif cmd not in ("sales", "sale_view") and not self.calendar_write:
            raise ValueError("role denied")
        owner = self.calendar_owner
        if cmd == "sales":
            return self._calendar(now, args[0])
        if cmd == "sale_targets":
            page = args[0]
            values = list(self.targets.values())
            choices = [(t.label, ["sale_pick", t.id]) for t in values[page*PAGE:(page+1)*PAGE]]
            if page:
                choices.append(("⬅ Назад", ["sale_targets", page-1]))
            if (page+1)*PAGE < len(values):
                choices.append(("Далее ➡", ["sale_targets", page+1]))
            return self._render(now, "К какому спектаклю или театру относится объявление?",
                                choices + [("Отмена", ["sales", 0])])
        if cmd == "sale_pick":
            target = self.targets[args[0]]
            return self._sale_date(now, {"target": target.id, "label": target.label})
        if cmd == "sale_date":
            date = cal.parse_date(args[0])
            if not now < date <= now+timedelta(days=730):
                raise ValueError("invalid opening date")
            draft["date"] = date.isoformat()
            return self._render(now, "Введите период продаж или короткое описание (до 120 символов).",
                                [("Отмена", ["sales", 0])], draft, "sale_period")
        if cmd == "sale_period":
            draft["period"] = cal._text(args[0], 120)
            return self._render(now, "Введите HTTPS-ссылку на официальную страницу театра или пропустите.",
                                [("Без ссылки", ["sale_url", None]), ("Отмена", ["sales", 0])],
                                draft, "sale_url")
        if cmd == "sale_url":
            draft["url"] = cal.official_reference(args[0])
            date = datetime.fromisoformat(draft["date"])
            return self._render(now, f'{draft["label"]}\n{date:%d.%m.%Y %H:%M} МСК\n{draft["period"]}'
                                + ("\n"+draft["url"] if draft["url"] else "")
                                + "\nВнесено вручную. Не подтверждает наличие билетов.",
                                [("Сохранить объявление", ["sale_save"]), ("Отмена", ["sales", 0])], draft)
        if cmd == "sale_save":
            date = datetime.fromisoformat(draft["date"])
            if "id" in draft:
                cal.edit(self.store, owner, draft["id"], draft["rev"], date,
                         draft["period"], draft["url"], now)
            else:
                target = self.targets[draft["target"]]
                if target.label != draft["label"]:
                    raise cal.CalendarConflict("target changed")
                cal.create(self.store, owner, target.id, target.label, date,
                           draft["period"], draft["url"], now)
            return self._render(now, "Объявление сохранено.",
                                [("Календарь продаж", ["sales", 0]), ("Главное меню", ["menu"])])
        sale = cal.get(self.store, owner, *args)
        if cmd == "sale_remind":
            rem.set_enabled(self.store, str(self.owner), sale.id, sale.revision,
                            not rem.active(self.store, str(self.owner), sale.id, sale.revision,
                                           calendar_owner=owner), now, calendar_owner=owner)
            return self._sale_detail(now, sale)
        if cmd == "sale_view":
            return self._sale_detail(now, sale)
        if cmd == "sale_edit":
            return self._sale_date(now, {"id": sale.id, "rev": sale.revision, "label": sale.label})
        if cmd == "sale_delete":
            return self._render(now, "Удалить объявление?",
                                [("Да, удалить", ["sale_remove", sale.id, sale.revision]),
                                 ("Отмена", ["sale_view", sale.id, sale.revision])])
        if cmd == "sale_remove":
            cal.remove(self.store, owner, sale.id, sale.revision)
            return self._calendar(now, 0)
        raise ValueError("invalid calendar action")

    def _action(self, now, action, draft):
        cmd, *args = action
        owner = str(self.owner)
        if cmd == "sales" or cmd.startswith("sale_"):
            return self._sale_action(now, cmd, args, draft)
        if cmd == "filters":
            return self._filter_menu(now, draft)
        if cmd == "confirm":
            return self._confirm(now, draft)
        if cmd.startswith(("filter_", "set_")):
            return self._filter_action(now, cmd, args, draft)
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
                tickets = saved.tickets if draft.get("preserve_tickets") else replace(
                    saved.tickets, quantity=draft["qty"],
                    max_price_kopecks=draft["budget"]*100 or None, adjacency=draft["adjacency"])
                selector, tickets = extra.apply(saved.selector, tickets, self._filters(draft))
                self.store.edit(owner, saved.revision, selector, tickets, now=now)
            else:
                target = self.targets[draft["target"]]
                selector, tickets = extra.apply(target.selector(uuid4().hex),
                    TicketFilter(draft["qty"], draft["budget"]*100 or None, draft["adjacency"]),
                    self._filters(draft))
                self.store.create(owner, selector, tickets, now=now)
            return self._render(now, "Подписка сохранена.",
                                [("Мои подписки", ["list", 0]), ("Главное меню", ["menu"])])
        if cmd in ("sub", "edit", "edit_filters", "toggle", "delete", "confirm_delete"):
            saved = self._saved(*args)
            identity, revision = saved.selector.id, saved.revision
            if cmd == "sub":
                return self._render(now, _line(saved, self.targets.values())+"\n"
                                    +extra.describe(extra.snapshot(saved.selector, saved.tickets)),
                                    [("Изменить условия", ["edit", identity, revision]),
                                     ("Изменить фильтры", ["edit_filters", identity, revision]),
                                     ("Приостановить" if saved.selector.enabled else "Возобновить",
                                      ["toggle", identity, revision]),
                                     ("Удалить", ["delete", identity, revision]),
                                     ("Назад", ["list", 0])])
            if cmd == "edit_filters":
                tickets = saved.tickets
                return self._filter_menu(now, {"id": identity, "rev": revision,
                    "label": _line(saved, self.targets.values()).splitlines()[0],
                    "qty": tickets.quantity, "budget": (tickets.max_price_kopecks or 0)//100,
                    "adjacency": tickets.adjacency, "preserve_tickets": True})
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
        if cmd == "ticket_demo":
            from theatre_radar.ticket_demo import run
            text = run(now)
        elif cmd == "found":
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
            elif session["step"] in ("qty", "budget", "sale_date", "sale_period", "sale_url",
                                      "set_dates", "set_days", "set_city", "set_sectors"):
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
            except cal.CalendarConflict:
                return self._render(now, "Объявление изменилось, недоступно или уже существует.",
                                    [("Календарь продаж", ["sales", 0]), ("Главное меню", ["menu"])])
            except Conflict:
                return self._render(now, "Подписка изменилась или недоступна.",
                                    [("Мои подписки", ["list", 0]), ("Главное меню", ["menu"])])
