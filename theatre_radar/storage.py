"""Local SQLite state for trusted application inputs; no network or delivery."""
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from theatre_radar.activity import ACTIVITY_SCHEMA
from theatre_radar.catalog import Subscription
from theatre_radar.catalog_storage import CATALOG_SCHEMA
from theatre_radar.delivery import DELIVERY_SCHEMA
from theatre_radar.sales_calendar import CALENDAR_SCHEMA
from theatre_radar.sales_reminders import REMINDER_SCHEMA
from theatre_radar.matching import TicketFilter

SCHEMA_VERSION = 13
MAX_OWNER_SUBSCRIPTIONS = 100
SCHEMA = (
    """CREATE TABLE subscriptions (
        owner TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL,
        deleted INTEGER NOT NULL CHECK(deleted IN (0,1)),
        spec TEXT NOT NULL, PRIMARY KEY(owner,id))""",
    """CREATE INDEX subscriptions_active ON subscriptions(owner,deleted)""",
)

EVENT_SCHEMA = (
    """CREATE TABLE events (
        source TEXT NOT NULL, performance TEXT NOT NULL, stamp TEXT NOT NULL,
        status TEXT NOT NULL, current_json TEXT, last_good_json TEXT,
        PRIMARY KEY(source,performance))""",
    """CREATE TABLE eligibility (
        owner TEXT NOT NULL, source TEXT NOT NULL, performance TEXT NOT NULL,
        groups_json TEXT NOT NULL, PRIMARY KEY(owner,source,performance),
        FOREIGN KEY(source,performance) REFERENCES events(source,performance))""",
    """CREATE TABLE outbox (
        owner TEXT NOT NULL, source TEXT NOT NULL, performance TEXT NOT NULL,
        revision INTEGER NOT NULL, stamp TEXT NOT NULL, status TEXT NOT NULL,
        body TEXT, PRIMARY KEY(owner,source,performance),
        CHECK(status IN ('pending','suspended','acknowledged','cancelled')),
        FOREIGN KEY(source,performance) REFERENCES events(source,performance))""",
    "CREATE INDEX outbox_status ON outbox(status)",
)


BOT_SCHEMA = (
    """CREATE TABLE bot_sessions (
        owner TEXT PRIMARY KEY, expires TEXT NOT NULL, payload TEXT NOT NULL)""",
    """CREATE TABLE bot_updates (
        owner TEXT NOT NULL, id INTEGER NOT NULL, PRIMARY KEY(owner,id))""",
)


DEMO_SCHEMA = (
    """CREATE TABLE demo_runtime (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        bot_id INTEGER NOT NULL, owner INTEGER NOT NULL, cursor INTEGER,
        cursor_at TEXT, phase TEXT NOT NULL CHECK(phase IN ('ready','inflight','held')),
        not_before TEXT)""",
)


def _identity(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 128
            or not value.strip() or not all(c.isprintable() for c in value)):
        raise ValueError("invalid identity")
    return value


def _version(value):
    if type(value) is not int or not 1 <= value < 2**63-1:
        raise ValueError("invalid revision")
    return value


def _encode(selector: Subscription, tickets: TicketFilter) -> str:
    if not isinstance(selector, Subscription) or not isinstance(tickets, TicketFilter):
        raise ValueError("typed subscription required")
    _identity(selector.id)
    if type(selector.enabled) is not bool:
        raise ValueError("invalid enabled flag")
    for value in (selector.production_id, selector.theatre_id, selector.work_id,
                  selector.person_id, selector.role, selector.genre, selector.city):
        if value is not None:
            _identity(value)
    if tickets.sectors is not None:
        if not isinstance(tickets.sectors, frozenset) or len(tickets.sectors) > 100:
            raise ValueError("invalid sectors")
        for value in tickets.sectors:
            _identity(value)
    if tickets.quantity > 100 or (tickets.max_price_kopecks is not None
                                  and tickets.max_price_kopecks > 2**53-1):
        raise ValueError("filter exceeds local bounds")
    sub, ticket = asdict(selector), asdict(tickets)
    for k in ("from_at", "until_at"):
        if sub[k] is not None:
            sub[k] = sub[k].isoformat()
    for data, key in ((sub, "weekdays"), (ticket, "sectors")):
        if data[key] is not None:
            data[key] = sorted(data[key])
    return json.dumps({"selector": sub, "tickets": ticket}, ensure_ascii=False,
                      sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True)
class SavedSubscription:
    owner: str
    revision: int
    selector: Subscription
    tickets: TicketFilter


def _decode(owner, revision, spec):
    data = json.loads(spec)
    sub, ticket = data["selector"], data["tickets"]
    for k in ("from_at", "until_at"):
        if sub[k] is not None:
            sub[k] = datetime.fromisoformat(sub[k])
    for data, key in ((sub, "weekdays"), (ticket, "sectors")):
        if data[key] is not None:
            data[key] = frozenset(data[key])
    return SavedSubscription(owner, revision, Subscription(**sub), TicketFilter(**ticket))


class Conflict(Exception):
    """Missing, deleted, duplicate or stale owner-scoped object."""


class Store:
    """Single-writer connection; short immediate transactions, WAL for disk files.

    Caller must authenticate owner identity before invoking these methods.
    Explicit v1-v12 to v13 migration; no schema downgrade or network side effects.
    """
    def __init__(self, path: str | Path):
        self.db = sqlite3.connect(path, timeout=5, isolation_level=None)
        try:
            self.db.execute("PRAGMA busy_timeout=5000")
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.execute("PRAGMA journal_mode=WAL")
            with self.transaction():
                version = self.db.execute("PRAGMA user_version").fetchone()[0]
                if version == 0:
                    for sql in SCHEMA:
                        self.db.execute(sql)
                if version in (0, 1):
                    for sql in EVENT_SCHEMA:
                        self.db.execute(sql)
                if version in (0, 1, 2):
                    for sql in CATALOG_SCHEMA:
                        self.db.execute(sql)
                if version in (0, 1, 2, 3):
                    for sql in BOT_SCHEMA:
                        self.db.execute(sql)
                if version in (0, 1, 2, 3, 4):
                    for sql in DELIVERY_SCHEMA:
                        self.db.execute(sql)
                if version in (0, 1, 2, 3, 4, 5):
                    for sql in DEMO_SCHEMA:
                        self.db.execute(sql)
                if version in (0, 1, 2, 3, 4, 5, 6):
                    for sql in CALENDAR_SCHEMA:
                        self.db.execute(sql)
                if version in (0, 1, 2, 3, 4, 5, 6, 7):
                    for sql in REMINDER_SCHEMA:
                        self.db.execute(sql)
                if version in (0, 1, 2, 3, 4, 5, 6, 7, 8):
                    for sql in ACTIVITY_SCHEMA:
                        self.db.execute(sql)
                if version in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9):
                    self.db.execute("""CREATE TABLE demo_role_binding (
                        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                        admin INTEGER NOT NULL,
                        FOREIGN KEY(singleton) REFERENCES demo_runtime(singleton))""")
                if version in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10):
                    from theatre_radar.enrollment import ENROLLMENT_SCHEMA
                    for sql in ENROLLMENT_SCHEMA:
                        self.db.execute(sql)
                if version in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11):
                    from theatre_radar.sales_reminders import SHARED_REMINDER_SCHEMA
                    self.db.execute(SHARED_REMINDER_SCHEMA)
                    self.db.execute("""INSERT INTO sale_reminders_new
                        SELECT owner,owner,sale_id,revision,minutes,phase,attempts FROM sale_reminders""")
                    self.db.execute("DROP TABLE sale_reminders")
                    self.db.execute("ALTER TABLE sale_reminders_new RENAME TO sale_reminders")
                    self.db.execute("""CREATE TABLE enrollment_runtime (
                        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                        cursor INTEGER, cursor_at TEXT,
                        phase TEXT NOT NULL CHECK(phase IN ('ready','inflight','held')),
                        not_before TEXT,
                        FOREIGN KEY(singleton) REFERENCES demo_enrollment(singleton))""")
                if version in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12):
                    from theatre_radar.reminder_history import HISTORY_SCHEMA
                    for sql in HISTORY_SCHEMA:
                        self.db.execute(sql)
                    self.db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
                elif version != SCHEMA_VERSION:
                    raise RuntimeError("unsupported schema version")
        except BaseException:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    @contextmanager
    def transaction(self):
        if self.db.in_transaction:
            self.db.execute("SAVEPOINT store_nested")
            try:
                yield
            except BaseException:
                self.db.execute("ROLLBACK TO store_nested")
                raise
            finally:
                self.db.execute("RELEASE store_nested")
            return
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def _after_change(self, owner, now):
        from theatre_radar.event_state import refresh_owner
        refresh_owner(self, owner, now if now is not None else datetime.now(timezone.utc))

    def create(self, owner: str, selector: Subscription, tickets: TicketFilter,
               *, now: datetime | None = None) -> SavedSubscription:
        owner = _identity(owner)
        spec = _encode(selector, tickets)
        with self.transaction():
            count = self.db.execute(
                "SELECT count(*) FROM subscriptions WHERE owner=? AND deleted=0", (owner,)
            ).fetchone()[0]
            if count >= MAX_OWNER_SUBSCRIPTIONS:
                raise Conflict("subscription limit")
            try:
                self.db.execute("INSERT INTO subscriptions VALUES (?,?,1,0,?)",
                                (owner, selector.id, spec))
            except sqlite3.IntegrityError as exc:
                raise Conflict("subscription already exists") from exc
            self._after_change(owner, now)
        return _decode(owner, 1, spec)

    def list(self, owner: str) -> tuple[SavedSubscription, ...]:
        owner = _identity(owner)
        rows = self.db.execute(
            "SELECT revision,spec FROM subscriptions WHERE owner=? AND deleted=0 ORDER BY id",
            (owner,)).fetchall()
        return tuple(_decode(owner, revision, spec) for revision, spec in rows)

    def edit(self, owner: str, expected_revision: int, selector: Subscription,
             tickets: TicketFilter, *, now: datetime | None = None) -> SavedSubscription:
        owner, revision = _identity(owner), _version(expected_revision)
        spec = _encode(selector, tickets)
        with self.transaction():
            cursor = self.db.execute(
                """UPDATE subscriptions SET spec=?, revision=revision+1
                   WHERE owner=? AND id=? AND revision=? AND deleted=0""",
                (spec, owner, selector.id, revision))
            if cursor.rowcount != 1:
                raise Conflict("missing or stale subscription")
            self._after_change(owner, now)
        return _decode(owner, revision+1, spec)

    def delete(self, owner: str, sub_id: str, expected_revision: int,
               *, now: datetime | None = None):
        owner, sub_id, revision = _identity(owner), _identity(sub_id), _version(expected_revision)
        with self.transaction():
            cursor = self.db.execute(
                """UPDATE subscriptions SET deleted=1, revision=revision+1, spec='{}'
                   WHERE owner=? AND id=? AND revision=? AND deleted=0""",
                (owner, sub_id, revision))
            if cursor.rowcount != 1:
                raise Conflict("missing or stale subscription")
            self._after_change(owner, now)
