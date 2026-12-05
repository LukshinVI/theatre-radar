"""Offline persistence of explicitly verified catalog metadata, not inventory."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json

CATALOG_SCHEMA = (
    """CREATE TABLE catalog_scopes (
        source TEXT NOT NULL, production TEXT NOT NULL, stamp TEXT NOT NULL,
        healthy INTEGER NOT NULL CHECK(healthy IN (0,1)), document TEXT,
        PRIMARY KEY(source,production))""",
    """CREATE TABLE catalog_event_ids (
        source TEXT NOT NULL, event TEXT NOT NULL, production TEXT NOT NULL,
        PRIMARY KEY(source,event),
        FOREIGN KEY(source,production) REFERENCES catalog_scopes(source,production))""",
    "CREATE INDEX catalog_event_scope ON catalog_event_ids(source,production)",
)
MAX_EVENTS = 1000
MAX_AGE = timedelta(hours=24)
MALY_BUY = "https://www.maly.ru/buy-tickets#/event/"


@dataclass(frozen=True)
class CatalogEvent:
    id: str
    starts_at: datetime
    city: str
    venue: str
    purchase_url: str | None = None


@dataclass(frozen=True)
class CatalogSnapshot:
    source: str
    production: str
    title: str
    observed_at: datetime
    events: tuple[CatalogEvent, ...]
    complete: bool = False


def _text(value, limit=128):
    if (not isinstance(value, str) or not 1 <= len(value) <= limit
            or value != value.strip() or not all(c.isprintable() for c in value)):
        raise ValueError("invalid catalog text")
    return value


def _utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("timezone-aware time required")
    return value.astimezone(timezone.utc)


def _stamp(value):
    return _utc(value).isoformat(timespec="microseconds")


def _fresh(observed, now, max_age):
    if not isinstance(max_age, timedelta) or max_age < timedelta(0):
        raise ValueError("invalid freshness window")
    return timedelta(0) <= _utc(now) - _utc(observed) <= max_age


def _pack(snapshot):
    _text(snapshot.source)
    _text(snapshot.production)
    _text(snapshot.title, 256)
    if (snapshot.complete is not True or not isinstance(snapshot.events, tuple)
            or not 1 <= len(snapshot.events) <= MAX_EVENTS):
        raise ValueError("complete nonempty verified catalog required")
    events, seen = [], set()
    for event in snapshot.events:
        if not isinstance(event, CatalogEvent):
            raise ValueError("invalid event")
        identity = _text(event.id)
        if identity in seen:
            raise ValueError("duplicate event identity")
        seen.add(identity)
        _utc(event.starts_at)
        _text(event.city)
        _text(event.venue, 256)
        link = event.purchase_url
        if link is not None and not (
                snapshot.source == "maly-ubs" and identity.isascii() and identity.isdecimal()
                and 1 <= len(identity) <= 12 and identity[0] != "0"
                and link == MALY_BUY + identity):
            raise ValueError("unsupported or mismatched purchase URL")
        events.append(dict(id=identity, starts_at=event.starts_at.isoformat(),
                           city=event.city, venue=event.venue, purchase_url=link))
    return json.dumps(dict(source=snapshot.source, production=snapshot.production,
                           title=snapshot.title, observed_at=_stamp(snapshot.observed_at),
                           events=sorted(events, key=lambda e: e["id"])),
                      ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _unpack(document):
    data = json.loads(document)
    events = tuple(CatalogEvent(e["id"], datetime.fromisoformat(e["starts_at"]),
                                e["city"], e["venue"], e["purchase_url"])
                   for e in data["events"])
    return CatalogSnapshot(data["source"], data["production"], data["title"],
                           datetime.fromisoformat(data["observed_at"]), events, True)


def _newer(db, key, stamp):
    old = db.execute("SELECT stamp FROM catalog_scopes WHERE source=? AND production=?", key).fetchone()
    return old is None or stamp > old[0]


def publish(store, snapshot: CatalogSnapshot, now: datetime, *, max_age=MAX_AGE) -> bool:
    """Accept only explicitly verified complete scope metadata from a trusted importer.

    Invalid metadata is rejected before mutation; the importer must record a
    failed observation separately. Nothing here proves source permission or seats.
    """
    if not isinstance(snapshot, CatalogSnapshot):
        raise ValueError("typed catalog snapshot required")
    document = _pack(snapshot)
    if not _fresh(snapshot.observed_at, now, max_age):
        return False
    key, stamp = (snapshot.source, snapshot.production), _stamp(snapshot.observed_at)
    db = store.db
    with store.transaction():
        if not _newer(db, key, stamp):
            return False
        for event in snapshot.events:
            row = db.execute("SELECT production FROM catalog_event_ids WHERE source=? AND event=?",
                             (snapshot.source, event.id)).fetchone()
            if row is not None and row[0] != snapshot.production:
                raise ValueError("conflicting event ownership")
        db.execute("""INSERT INTO catalog_scopes VALUES (?,?,?,1,?)
                      ON CONFLICT(source,production) DO UPDATE SET
                      stamp=excluded.stamp,healthy=1,document=excluded.document""",
                   (*key, stamp, document))
        # Retain historical ownership: an event ID cannot silently change production.
        db.executemany("INSERT INTO catalog_event_ids VALUES (?,?,?) ON CONFLICT(source,event) DO NOTHING",
                       ((snapshot.source, e.id, snapshot.production) for e in snapshot.events))
    return True


def mark_failed(store, source: str, production: str, observed_at: datetime, now: datetime,
                *, max_age=MAX_AGE) -> bool:
    key = (_text(source), _text(production))
    if not _fresh(observed_at, now, max_age):
        return False
    stamp = _stamp(observed_at)
    db = store.db
    with store.transaction():
        if not _newer(db, key, stamp):
            return False
        db.execute("""INSERT INTO catalog_scopes VALUES (?,?,?,0,NULL)
                      ON CONFLICT(source,production) DO UPDATE SET stamp=excluded.stamp,healthy=0""",
                   (*key, stamp))
    return True


def current(store, source: str, production: str, now: datetime,
            *, max_age=MAX_AGE) -> CatalogSnapshot | None:
    key = (_text(source), _text(production))
    _utc(now)
    row = store.db.execute("SELECT healthy,document FROM catalog_scopes WHERE source=? AND production=?",
                           key).fetchone()
    if row is None or not row[0] or row[1] is None:
        return None
    snapshot = _unpack(row[1])
    return snapshot if _fresh(snapshot.observed_at, now, max_age) else None


def last_good(store, source: str, production: str) -> CatalogSnapshot | None:
    """Historical evidence only; never use for current monitoring decisions."""
    row = store.db.execute("SELECT document FROM catalog_scopes WHERE source=? AND production=?",
                           (_text(source), _text(production))).fetchone()
    return _unpack(row[0]) if row is not None and row[0] is not None else None
