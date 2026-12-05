"""Offline durable notification delivery lifecycle; no external transport.

Only a definitely unaccepted request may be retried automatically. A crash
after the send boundary or ambiguous outcome requires explicit reconciliation.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
import json
from uuid import uuid4

from theatre_radar.event_state import Notice, pending

DELIVERY_SCHEMA = (
    """CREATE TABLE delivery (
        owner TEXT NOT NULL, source TEXT NOT NULL, performance TEXT NOT NULL,
        token TEXT NOT NULL, revision INTEGER NOT NULL, fingerprint TEXT NOT NULL,
        phase TEXT NOT NULL CHECK(phase IN ('claimed','sending','retry','held','uncertain')),
        attempts INTEGER NOT NULL, deadline TEXT NOT NULL,
        PRIMARY KEY(owner,source,performance),
        FOREIGN KEY(owner,source,performance) REFERENCES outbox(owner,source,performance))""",
    """CREATE TABLE delivery_limits (
        owner TEXT PRIMARY KEY, not_before TEXT NOT NULL)""",
)
LEASE_AGE = timedelta(seconds=30)
MAX_ATTEMPTS = 5
MAX_RETRY_AFTER = 86400


class Outcome(str, Enum):
    DELIVERED = "delivered"
    RETRY = "retry"  # Proven not accepted.
    RATE_LIMITED = "rate_limited"  # Proven not accepted.
    REJECTED = "rejected"  # Permanent until operator action.
    UNCERTAIN = "uncertain"


@dataclass(frozen=True)
class Lease:
    owner: str
    source: str
    performance: str
    token: str
    revision: int

    @property
    def key(self):
        return self.owner, self.source, self.performance


def _utc(now):
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("timezone-aware time required")
    return now.astimezone(timezone.utc)


def _stamp(now):
    return _utc(now).isoformat(timespec="microseconds")


def _owner(owner):
    if (not isinstance(owner, str) or not 1 <= len(owner) <= 128
            or not owner.strip() or not all(c.isprintable() for c in owner)):
        raise ValueError("invalid owner")
    return owner


def _fingerprint(payload):
    # Exclude observation time and subscription revisions, but not any user-
    # visible event details or the confidence of the matching seat group.
    return json.dumps([payload["signature"], payload["title"], payload["theatre"],
                       payload["starts_at"], payload["option"]["adjacency"]],
                      ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _recover(db, owner, now):
    stamp = _stamp(now)
    db.execute("""UPDATE delivery SET phase='uncertain'
                  WHERE owner=? AND phase='sending' AND deadline<=?""", (owner, stamp))
    db.execute("""UPDATE delivery SET phase='retry'
                  WHERE owner=? AND phase='claimed' AND deadline<=?""", (owner, stamp))


def recover(store, owner: str, now: datetime):
    """Expire abandoned claims safely; never replay an abandoned send."""
    with store.transaction():
        _recover(store.db, _owner(owner), _utc(now))


def _row(db, lease):
    return db.execute("""SELECT phase,attempts,deadline,fingerprint FROM delivery
                         WHERE owner=? AND source=? AND performance=? AND token=? AND revision=?""",
                      (*lease.key, lease.token, lease.revision)).fetchone()


def _find(store, key, now):
    return next((n for n in pending(store, now)
                 if (n.owner,n.source,n.performance) == key), None)


def _limited(db, owner, now):
    limit = db.execute("SELECT not_before FROM delivery_limits WHERE owner=?", (owner,)).fetchone()
    return limit is not None and limit[0] > _stamp(now)


def claim(store, owner: str, now: datetime) -> Lease | None:
    """Claim a fresh intent for the configured recipient, without starting a send."""
    owner, now = _owner(owner), _utc(now)
    db = store.db
    with store.transaction():
        _recover(db, owner, now)
        if _limited(db, owner, now):
            return None
        # A single recipient has at most one active delivery attempt.
        if db.execute("SELECT 1 FROM delivery WHERE owner=? AND phase IN ('claimed','sending')",
                      (owner,)).fetchone():
            return None
        for notice in pending(store, now):
            if notice.owner != owner:
                continue
            key = (owner, notice.source, notice.performance)
            old = db.execute("""SELECT phase,attempts,deadline FROM delivery
                                WHERE owner=? AND source=? AND performance=?""", key).fetchone()
            if old is not None and (old[0] != "retry" or old[2] > _stamp(now)):
                continue
            attempts = old[1] if old else 0
            token = uuid4().hex
            db.execute("""INSERT INTO delivery VALUES (?,?,?,?,?,?,'claimed',?,?)
                          ON CONFLICT(owner,source,performance) DO UPDATE SET
                          token=excluded.token,revision=excluded.revision,fingerprint=excluded.fingerprint,
                          phase='claimed',attempts=excluded.attempts,deadline=excluded.deadline""",
                       (*key, token, notice.revision, _fingerprint(notice.payload), attempts,
                        _stamp(now+LEASE_AGE)))
            return Lease(*key, token, notice.revision)
    return None


def begin(store, lease: Lease, now: datetime) -> Notice | None:
    """Commit the possibly-sent boundary before a caller could attempt transport.

    The caller must send immediately (no queueing) or report definitely unsent.
    The returned notice is re-read from durable current state, not caller input.
    """
    now = _utc(now)
    db = store.db
    with store.transaction():
        _recover(db, lease.owner, now)
        row = _row(db, lease)
        if row is None or row[0] != "claimed":
            return None
        notice = _find(store, lease.key, now)
        if notice is None or notice.revision != lease.revision or _limited(db, lease.owner, now):
            db.execute("""UPDATE delivery SET phase='retry',deadline=?
                          WHERE owner=? AND source=? AND performance=?""", (_stamp(now), *lease.key))
            return None
        db.execute("""UPDATE delivery SET phase='sending',attempts=attempts+1,deadline=?
                      WHERE owner=? AND source=? AND performance=?""", (_stamp(now+LEASE_AGE), *lease.key))
        return notice


def _ack_matching(db, key, fingerprint):
    row = db.execute("""SELECT status,body FROM outbox
                        WHERE owner=? AND source=? AND performance=?""", key).fetchone()
    if (row is not None and row[0] in ("pending","suspended") and row[1] is not None
            and _fingerprint(json.loads(row[1])) == fingerprint):
        db.execute("""UPDATE outbox SET status='acknowledged',body=NULL
                      WHERE owner=? AND source=? AND performance=?""", key)


def _drop(db, key):
    db.execute("DELETE FROM delivery WHERE owner=? AND source=? AND performance=?", key)


def finish(store, lease: Lease, outcome: Outcome, now: datetime,
           *, retry_after: int | None = None) -> bool:
    """Record a trusted transport outcome. No real transport is provided."""
    now = _utc(now)
    if not isinstance(outcome, Outcome):
        raise ValueError("typed outcome required")
    if retry_after is not None and (outcome != Outcome.RATE_LIMITED
            or type(retry_after) is not int or retry_after < 0):
        raise ValueError("invalid retry-after")
    db = store.db
    with store.transaction():
        row = _row(db, lease)
        if row is None or row[0] != "sending":
            return False
        _, attempts, _, fingerprint = row
        if outcome == Outcome.DELIVERED:
            _ack_matching(db, lease.key, fingerprint)
            _drop(db, lease.key)
            return True
        delay = min(300, 5*2**min(attempts-1, 6))
        phase = "retry"
        if outcome == Outcome.UNCERTAIN:
            phase = "uncertain"
        elif outcome == Outcome.REJECTED or attempts >= MAX_ATTEMPTS:
            phase = "held"
        if outcome == Outcome.RATE_LIMITED:
            delay = max(delay, retry_after or 0)
            if delay > MAX_RETRY_AFTER:
                # A very large valid provider delay must not be shortened into
                # an automatic retry. Hold all recipient deliveries indefinitely.
                limit = "9999-12-31T23:59:59.999999+00:00"
                phase = "held"
                delay = MAX_RETRY_AFTER
            else:
                limit = _stamp(now+timedelta(seconds=delay))
            db.execute("""INSERT INTO delivery_limits VALUES (?,?)
                          ON CONFLICT(owner) DO UPDATE SET not_before=max(not_before,excluded.not_before)""",
                       (lease.owner, limit))
        db.execute("""UPDATE delivery SET phase=?,deadline=?
                      WHERE owner=? AND source=? AND performance=?""",
                   (phase, _stamp(now+timedelta(seconds=delay)), *lease.key))
        return True


def resolve(store, owner: str, source: str, performance: str, *, delivered: bool) -> bool:
    """Explicit operator reconciliation; never infer a delivery from a timeout.

    delivered=False is an assertion that retry is safe, not a convenience reset.
    Recipient-wide rate limits remain in force.
    """
    if type(delivered) is not bool:
        raise ValueError("explicit delivery decision required")
    key = (_owner(owner), source, performance)
    db = store.db
    with store.transaction():
        row = db.execute("""SELECT phase,fingerprint FROM delivery
                            WHERE owner=? AND source=? AND performance=?""", key).fetchone()
        if row is None or row[0] not in ("held","uncertain"):
            return False
        if delivered:
            _ack_matching(db, key, row[1])
        _drop(db, key)
        return True
