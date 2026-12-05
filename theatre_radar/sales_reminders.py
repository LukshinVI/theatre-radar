"""Opt-in reminders of manual announcements, not verified inventory."""
from dataclasses import dataclass
from datetime import timedelta

from theatre_radar import sales_calendar as cal
from theatre_radar.delivery import Outcome

REMINDER_SCHEMA = (
    """CREATE TABLE sale_reminders (
        owner TEXT NOT NULL, sale_id TEXT NOT NULL, revision INTEGER NOT NULL,
        minutes INTEGER NOT NULL CHECK(minutes IN (1440,15)),
        phase TEXT NOT NULL CHECK(phase IN ('pending','sending','sent','uncertain','held','expired','disabled')),
        attempts INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(owner,sale_id,minutes),
        FOREIGN KEY(owner,sale_id) REFERENCES manual_sales(owner,id) ON DELETE CASCADE)""",
)
SLOTS = (1440, 15)
MAX_ATTEMPTS = 5


@dataclass(frozen=True)
class Reminder:
    sale: cal.Sale
    minutes: int


def set_enabled(store, owner, identity, revision, value, now):
    if type(value) is not bool:
        raise ValueError("invalid reminder preference")
    with store.transaction():
        sale = cal.get(store, owner, identity, revision)
        if value and sale.opens_at <= cal._instant(now):
            raise ValueError("opening already elapsed")
        if value:
            for minutes in SLOTS:
                # A toggle must not resurrect a sent or uncertain reminder.
                # Disabled rows retain the terminal result; pending rows can
                # be re-enabled only while the same announcement is current.
                store.db.execute(
                    """INSERT OR IGNORE INTO sale_reminders
                       (owner,sale_id,revision,minutes,phase) VALUES (?,?,?,?,'pending')""",
                    (owner, identity, revision, minutes))
        else:
            store.db.execute(
                """UPDATE sale_reminders SET phase='disabled' WHERE owner=? AND sale_id=?
                   AND revision=? AND phase='pending'""", (owner, identity, revision))
            return
        store.db.execute(
            """UPDATE sale_reminders SET phase='pending' WHERE owner=? AND sale_id=?
               AND revision=? AND phase='disabled'""", (owner, identity, revision))


def active(store, owner, identity, revision):
    return store.db.execute(
        """SELECT 1 FROM sale_reminders WHERE owner=? AND sale_id=? AND revision=?
           AND phase='pending'""", (owner, identity, revision)).fetchone() is not None


def can_enable(store, owner, sale, now):
    rows = dict(store.db.execute(
        "SELECT minutes,phase FROM sale_reminders WHERE owner=? AND sale_id=? AND revision=?",
        (owner, sale.id, sale.revision)))
    return any(rows.get(minutes) in (None, "disabled") and
               not _window(sale, minutes, cal._instant(now))[1] for minutes in SLOTS)


def _window(sale, minutes, now):
    start = sale.opens_at-timedelta(minutes=minutes)
    end = sale.opens_at-timedelta(minutes=15) if minutes == 1440 else sale.opens_at
    return start <= now < end, now >= end


def claim(store, owner, now):
    """Mark one due reminder as possibly sent, transactionally.

    A single exclusive demo runner owns all transport. Recovery of a
    previously interrupted attempt is conservative: never retry uncertainty.
    """
    now = cal._instant(now)
    with store.transaction():
        store.db.execute("UPDATE sale_reminders SET phase='uncertain' WHERE owner=? AND phase='sending'",
                         (owner,))
        candidates = []
        for sale in cal.entries(store, owner):
            rows = store.db.execute(
                """SELECT minutes FROM sale_reminders WHERE owner=? AND sale_id=?
                   AND revision=? AND phase='pending'""", (owner, sale.id, sale.revision)).fetchall()
            for (minutes,) in rows:
                due, expired = _window(sale, minutes, now)
                key = (owner, sale.id, sale.revision, minutes)
                if expired:
                    store.db.execute(
                        """UPDATE sale_reminders SET phase='expired' WHERE owner=? AND sale_id=?
                           AND revision=? AND minutes=?""", key)
                elif due:
                    candidates.append(Reminder(sale, minutes))
        if not candidates:
            return None
        result = min(candidates, key=lambda x: (x.sale.opens_at, x.minutes, x.sale.id))
        store.db.execute(
            """UPDATE sale_reminders SET phase='sending',attempts=attempts+1
               WHERE owner=? AND sale_id=? AND revision=? AND minutes=? AND phase='pending'""",
            (owner, result.sale.id, result.sale.revision, result.minutes))
        return result


def finish(store, owner, reminder, outcome):
    if not isinstance(outcome, Outcome):
        raise ValueError("invalid outcome")
    key = (owner, reminder.sale.id, reminder.sale.revision, reminder.minutes)
    with store.transaction():
        row = store.db.execute(
            """SELECT attempts FROM sale_reminders WHERE owner=? AND sale_id=?
               AND revision=? AND minutes=? AND phase='sending'""", key).fetchone()
        if row is None:
            return False
        if outcome == Outcome.DELIVERED:
            phase = "sent"
        elif outcome == Outcome.RATE_LIMITED and row[0] < MAX_ATTEMPTS:
            phase = "pending"
        elif outcome in (Outcome.REJECTED, Outcome.RATE_LIMITED):
            phase = "held"
        else:
            phase = "uncertain"
        store.db.execute(
            """UPDATE sale_reminders SET phase=? WHERE owner=? AND sale_id=?
               AND revision=? AND minutes=?""", (phase, *key))
        return True


def message(reminder):
    sale = reminder.sale
    return (f"🔔 Напоминание об открытии продаж\n{sale.label}\n"
            f"Начало: {sale.opens_at:%d.%m.%Y %H:%M} МСК\n{sale.period}\n"
            "По вручную внесённому объявлению. Наличие билетов не проверено."
            + ("\n"+sale.url if sale.url else ""))


def clear(store, owner, identity, revision, *, same_time):
    """Preserve terminal outcomes if the announced opening time is unchanged."""
    if same_time:
        store.db.execute(
            """UPDATE sale_reminders SET revision=?,
               phase=CASE WHEN phase='pending' THEN 'disabled'
                          WHEN phase='sending' THEN 'uncertain' ELSE phase END
               WHERE owner=? AND sale_id=?""", (revision, owner, identity))
    else:
        store.db.execute("DELETE FROM sale_reminders WHERE owner=? AND sale_id=?", (owner, identity))
