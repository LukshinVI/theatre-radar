"""Owner-scoped manually entered sale-opening facts, never inventory evidence."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
import sqlite3
from urllib.parse import urlsplit
from uuid import uuid4

CALENDAR_SCHEMA = (
    """CREATE TABLE manual_sales (
        owner TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL,
        target TEXT NOT NULL, label TEXT NOT NULL, opens_at TEXT NOT NULL,
        period TEXT NOT NULL, url TEXT, PRIMARY KEY(owner,id),
        UNIQUE(owner,target,opens_at,period))""",
    "CREATE INDEX manual_sales_order ON manual_sales(owner,opens_at,id)",
)
MSK = timezone(timedelta(hours=3))
MAX_RECORDS = 200
DATE = re.compile(r"[0-9]{2}\.[0-9]{2}\.[0-9]{4} [0-9]{2}:[0-9]{2}\Z")
OFFICIAL_HOSTS = frozenset({
    "lenkom.ru", "www.lenkom.ru", "maly.ru", "www.maly.ru",
    "vakhtangov.ru", "www.vakhtangov.ru", "bolshoi.ru", "www.bolshoi.ru",
})


class CalendarConflict(Exception):
    """Missing, stale, duplicate or bounded record."""


@dataclass(frozen=True)
class Sale:
    id: str
    revision: int
    target: str
    label: str
    opens_at: datetime
    period: str
    url: str | None


def _text(value, limit):
    if (not isinstance(value, str) or not 1 <= len(value) <= limit
            or value != value.strip() or not all(c.isprintable() for c in value)):
        raise ValueError("invalid calendar text")
    return value


def _instant(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("timezone-aware datetime required")
    return value.astimezone(MSK)


def parse_date(value):
    if not isinstance(value, str) or not DATE.fullmatch(value):
        raise ValueError("explicit date and time required")
    return datetime.strptime(value, "%d.%m.%Y %H:%M").replace(tzinfo=MSK)


def official_reference(value):
    """Validate a plain HTTPS reference, never fetch or resolve it."""
    if value is None:
        return None
    if (not isinstance(value, str) or not 1 <= len(value) <= 500
            or not value.isascii() or any(c.isspace() or not c.isprintable() for c in value)
            or "\\" in value):
        raise ValueError("invalid reference")
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or parsed.netloc not in OFFICIAL_HOSTS
            or parsed.fragment or parsed.query):
        raise ValueError("official theatre page required")
    return value


def _values(owner, target, label, opens_at, period, url, now):
    _text(owner, 128)
    _text(target, 64)
    _text(label, 120)
    _text(period, 120)
    instant, current = _instant(opens_at), _instant(now)
    if not current < instant <= current + timedelta(days=730):
        raise ValueError("sale opening must be within the next two years")
    return target, label, instant.isoformat(), period, official_reference(url)


def _sale(row):
    return Sale(row[0], row[1], row[2], row[3], datetime.fromisoformat(row[4]), row[5], row[6])


def entries(store, owner):
    return tuple(_sale(row) for row in store.db.execute(
        """SELECT id,revision,target,label,opens_at,period,url FROM manual_sales
           WHERE owner=? ORDER BY opens_at,id""", (_text(owner, 128),)))


def get(store, owner, identity, revision):
    if type(revision) is not int or revision < 1:
        raise ValueError("invalid calendar revision")
    row = store.db.execute(
        """SELECT id,revision,target,label,opens_at,period,url FROM manual_sales
           WHERE owner=? AND id=? AND revision=?""",
        (_text(owner, 128), _text(identity, 64), revision)).fetchone()
    if row is None:
        raise CalendarConflict("stale calendar record")
    return _sale(row)


def create(store, owner, target, label, opens_at, period, url, now):
    values = _values(owner, target, label, opens_at, period, url, now)
    identity = uuid4().hex
    with store.transaction():
        if store.db.execute("SELECT count(*) FROM manual_sales WHERE owner=?",
                            (owner,)).fetchone()[0] >= MAX_RECORDS:
            raise CalendarConflict("calendar limit reached")
        try:
            store.db.execute("INSERT INTO manual_sales VALUES (?,?,1,?,?,?,?,?)",
                             (owner, identity, *values))
        except sqlite3.IntegrityError:
            raise CalendarConflict("duplicate calendar record") from None
        return get(store, owner, identity, 1)


def edit(store, owner, identity, revision, opens_at, period, url, now):
    with store.transaction():
        old = get(store, owner, identity, revision)
        values = _values(owner, old.target, old.label, opens_at, period, url, now)
        try:
            store.db.execute(
                """UPDATE manual_sales SET target=?,label=?,opens_at=?,period=?,url=?,revision=revision+1
                   WHERE owner=? AND id=? AND revision=?""",
                (*values, owner, identity, revision))
        except sqlite3.IntegrityError:
            raise CalendarConflict("duplicate calendar record") from None
        from theatre_radar.sales_reminders import clear
        clear(store, owner, identity, revision+1, same_time=old.opens_at == _instant(opens_at))
        return get(store, owner, identity, revision+1)


def remove(store, owner, identity, revision):
    with store.transaction():
        get(store, owner, identity, revision)
        store.db.execute("DELETE FROM manual_sales WHERE owner=? AND id=? AND revision=?",
                         (owner, identity, revision))
