"""Offline Russian-language command handler for a future Telegram bot.

Accept only a private-chat message from an allowlisted sender. The transport
must authenticate the Telegram update before calling this module. No token,
HTTP client, callback transport or outbound send is included.
"""
from dataclasses import dataclass, replace
from datetime import datetime
import re
from uuid import uuid4

from theatre_radar.catalog import Subscription
from theatre_radar.matching import TicketFilter
from theatre_radar.storage import Conflict, Store

MAX_TEXT = 1000
PAGE_SIZE = 8
TARGET_ID = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
SUB_ID = re.compile(r"[a-f0-9]{32}\Z")
FIELDS = frozenset({"production_id", "theatre_id", "work_id", "person_id", "genre", "city"})
ADJACENCY = {"any": "любые места", "confirmed": "подтверждённое соседство",
             "inferred": "предполагаемое соседство"}
HELP = (
    "Тестовый интерфейс Theatre Radar. Мониторинг и отправка билетов пока отключены.\n"
    "/catalog [страница] — доступные цели\n"
    "/add ЦЕЛЬ КОЛИЧЕСТВО БЮДЖЕТ any|confirmed|inferred\n"
    "Бюджет — рубли за билет, 0 — без ограничения.\n"
    "/list [страница] — подписки и версии\n"
    "/edit ID ВЕРСИЯ КОЛИЧЕСТВО БЮДЖЕТ any|confirmed|inferred\n"
    "/pause ID ВЕРСИЯ, /resume ID ВЕРСИЯ, /delete ID ВЕРСИЯ"
)


@dataclass(frozen=True)
class Target:
    """Operator-curated selector with a display name, not user-supplied SQL."""
    id: str
    label: str
    field: str
    value: str
    role: str | None = None

    def __post_init__(self):
        if (not TARGET_ID.fullmatch(self.id) or self.field not in FIELDS
                or not isinstance(self.label, str) or not 1 <= len(self.label) <= 120
                or not all(c.isprintable() for c in self.label)
                or not isinstance(self.value, str) or not self.value.strip()
                or len(self.value) > 128 or not all(c.isprintable() for c in self.value)
                or (self.role is not None and self.field != "person_id")):
            raise ValueError("invalid catalog target")

    def selector(self, identity):
        return Subscription(identity, **{self.field: self.value}, role=self.role)


@dataclass(frozen=True)
class Message:
    """Minimal trusted transport projection of a Telegram message."""
    sender_id: int
    chat_id: int
    chat_type: str
    text: str


def _positive(value, limit):
    if not value.isascii() or not value.isdecimal() or len(value) > 12:
        raise ValueError("invalid number")
    number = int(value)
    if not 1 <= number <= limit:
        raise ValueError("number out of range")
    return number


def _filter(quantity, budget, adjacency):
    count = _positive(quantity, 100)
    rubles = 0 if budget == "0" else _positive(budget, 10_000_000)
    return TicketFilter(count, rubles*100 if rubles else None, adjacency)


def _line(saved, labels):
    selector, tickets = saved.selector, saved.tickets
    # Match the primary selector; optional date/city filters are not a new target.
    base = replace(selector, enabled=True, weekdays=None, from_at=None, until_at=None)
    exact = [t.label for t in labels if t.selector(selector.id) == base]
    broader = [t.label for t in labels if t.field != "city" and
               t.selector(selector.id) == replace(base, city=None)]
    matches = exact or broader
    target = matches[0] if len(matches) == 1 else "Индивидуальная подписка"
    price = ("без лимита" if tickets.max_price_kopecks is None else
             f"{tickets.max_price_kopecks // 100}.{tickets.max_price_kopecks % 100:02d} ₽/билет")
    state = "активна" if selector.enabled else "на паузе"
    return (f"{target} · {state}\n{tickets.quantity} бил., {price}, "
            f"{ADJACENCY[tickets.adjacency]}\nID {selector.id}, версия {saved.revision}")


class CommandBot:
    def __init__(self, store: Store, targets: tuple[Target, ...],
                 allowed_users: frozenset[int]):
        if any(type(x) is not int or x <= 0 for x in allowed_users):
            raise ValueError("invalid allowlist")
        if len(targets) > 100 or len({t.id for t in targets}) != len(targets):
            raise ValueError("invalid target catalog")
        self.store = store
        self.targets = {t.id: t for t in targets}
        self.allowed = frozenset(allowed_users)

    def handle(self, message: Message, now: datetime) -> str | None:
        if (not isinstance(message, Message) or message.chat_type != "private"
                or type(message.sender_id) is not int or type(message.chat_id) is not int
                or message.sender_id != message.chat_id or message.sender_id not in self.allowed):
            return None
        if not isinstance(message.text, str) or len(message.text) > MAX_TEXT:
            return "Некорректная команда. /help"
        parts = message.text.split()
        if not parts:
            return HELP
        cmd, args = parts[0], parts[1:]
        owner = str(message.sender_id)
        try:
            if cmd in ("/start", "/help") and not args:
                return HELP
            if cmd == "/catalog" and len(args) <= 1:
                page = _positive(args[0], 100) if args else 1
                subset = list(self.targets.values())[(page-1)*PAGE_SIZE:page*PAGE_SIZE]
                return "\n".join(f"{t.id} — {t.label}" for t in subset) or "На этой странице нет целей."
            if cmd == "/list" and len(args) <= 1:
                page = _positive(args[0], 100) if args else 1
                saved = self.store.list(owner)
                subset = saved[(page-1)*PAGE_SIZE:page*PAGE_SIZE]
                return ("\n\n".join(_line(s, self.targets.values()) for s in subset)
                        if subset else "На этой странице нет подписок.")
            if cmd == "/add" and len(args) == 4:
                target = self.targets.get(args[0])
                if target is None:
                    return "Цель не найдена. /catalog"
                tickets = _filter(*args[1:])
                saved = self.store.create(owner, target.selector(uuid4().hex), tickets, now=now)
                return "Подписка создана.\n" + _line(saved, self.targets.values())
            if ((cmd == "/edit" and len(args) == 5)
                    or (cmd in ("/pause", "/resume", "/delete") and len(args) == 2)):
                identity, revision = args[:2]
                if not SUB_ID.fullmatch(identity):
                    raise ValueError("invalid subscription ID")
                version = _positive(revision, 10**12-1)
                saved = next((s for s in self.store.list(owner)
                              if s.selector.id == identity and s.revision == version), None)
                if saved is None:
                    raise Conflict("missing or stale")
                if cmd == "/delete":
                    self.store.delete(owner, identity, version, now=now)
                    return "Подписка удалена."
                selector, tickets = saved.selector, saved.tickets
                if cmd == "/edit":
                    tickets = replace(_filter(*args[2:]), sectors=tickets.sectors)
                else:
                    selector = replace(selector, enabled=cmd == "/resume")
                updated = self.store.edit(owner, version, selector, tickets, now=now)
                return "Подписка обновлена.\n" + _line(updated, self.targets.values())
        except Conflict:
            return "Подписка недоступна или её версия изменилась. /list"
        except ValueError:
            return "Некорректные параметры. /help"
        return HELP
