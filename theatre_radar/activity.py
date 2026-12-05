"""Bounded structured recipient activity; never store raw messages or drafts."""
from datetime import datetime, timezone

ACTIVITY_SCHEMA = (
    """CREATE TABLE recipient_activity (
        id INTEGER PRIMARY KEY, owner TEXT NOT NULL, stamp TEXT NOT NULL,
        action TEXT NOT NULL)""",
    "CREATE INDEX recipient_activity_owner ON recipient_activity(owner,id)",
)
LIMIT = 500
ACTIONS = frozenset({"interaction", "subscription_created", "subscription_edited",
                     "subscription_toggled", "subscription_deleted", "calendar_view",
                     "reminder_toggled", "demo_view"})


def record(store, owner, now, action):
    if (not isinstance(owner, str) or not owner.isascii() or not owner.isdecimal()
            or not 1 <= int(owner) < 2**63 or action not in ACTIONS
            or not isinstance(now, datetime) or now.utcoffset() is None):
        raise ValueError("invalid activity event")
    with store.transaction():
        store.db.execute("INSERT INTO recipient_activity(owner,stamp,action) VALUES (?,?,?)",
                         (owner, now.astimezone(timezone.utc).isoformat(), action))
        store.db.execute(
            """DELETE FROM recipient_activity WHERE owner=? AND id IN (
               SELECT id FROM recipient_activity WHERE owner=? ORDER BY id DESC LIMIT -1 OFFSET ?)""",
            (owner, owner, LIMIT))


def recent(store, owner, limit=10):
    if type(limit) is not int or not 1 <= limit <= LIMIT:
        raise ValueError("invalid activity limit")
    return tuple(store.db.execute(
        "SELECT stamp,action FROM recipient_activity WHERE owner=? ORDER BY id DESC LIMIT ?",
        (owner, limit)))
