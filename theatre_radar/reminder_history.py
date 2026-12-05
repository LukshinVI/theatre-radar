"""Bounded reminder-attempt metadata, independent of the mutable calendar."""
from datetime import datetime, timezone

from theatre_radar.delivery import Outcome

HISTORY_SCHEMA = (
    """CREATE TABLE reminder_history (
        id INTEGER PRIMARY KEY, owner TEXT NOT NULL, stamp TEXT NOT NULL,
        sale_id TEXT NOT NULL, revision INTEGER NOT NULL, label TEXT NOT NULL,
        opens_at TEXT NOT NULL, minutes INTEGER NOT NULL,
        outcome TEXT NOT NULL CHECK(outcome IN ('delivered','rate_limited','rejected','uncertain')))""",
    "CREATE INDEX reminder_history_owner ON reminder_history(owner,id)",
)
LIMIT = 1000


def begin(store, owner, reminder, now):
    """Persist conservative uncertainty before possible transport acceptance.

    Caller commits this row together with the reminder claim before sending.
    No token, text body, raw response or message identifier is recorded.
    """
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("timezone-aware time required")
    sale = reminder.sale
    cursor = store.db.execute(
        """INSERT INTO reminder_history(owner,stamp,sale_id,revision,label,opens_at,minutes,outcome)
           VALUES (?,?,?,?,?,?,?,'uncertain')""",
        (owner, now.astimezone(timezone.utc).isoformat(), sale.id, sale.revision,
         sale.label, sale.opens_at.isoformat(), reminder.minutes))
    store.db.execute(
        """DELETE FROM reminder_history WHERE id IN (
           SELECT id FROM reminder_history ORDER BY id DESC LIMIT -1 OFFSET ?)""", (LIMIT,))
    return cursor.lastrowid


def finish(store, owner, identity, outcome):
    if not isinstance(outcome, Outcome):
        raise ValueError("invalid delivery outcome")
    value = outcome.value if outcome != Outcome.RETRY else "uncertain"
    cursor = store.db.execute(
        "UPDATE reminder_history SET outcome=? WHERE id=? AND owner=? AND outcome='uncertain'",
        (value, identity, owner))
    if cursor.rowcount != 1:
        raise RuntimeError("missing reminder history attempt")


def recent(store, owner, limit=10):
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("invalid history limit")
    return tuple(store.db.execute(
        """SELECT stamp,label,opens_at,minutes,outcome FROM reminder_history
           WHERE owner=? ORDER BY id DESC LIMIT ?""", (owner, limit)))
