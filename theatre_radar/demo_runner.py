"""Restart-safe single-step private Telegram demo runner.

This component handles UI messages only. The caller must enforce exclusive
process ownership of the database and bot. No provider traffic or ticket
delivery is connected here.
"""
from datetime import datetime, timedelta, timezone

from theatre_radar.delivery import Outcome
from theatre_radar import sales_reminders as rem
from theatre_radar.button_bot import Panel
from theatre_radar.role_bot import RoleBot
from theatre_radar.telegram import MAX_BATCH, Reply, Telegram, _document, _integer, _mapping

OFFSET_AGE = timedelta(days=1)
FAILURE_DELAY = 60
MAX_COOLDOWN = 86400
FOREVER = "9999-12-31T23:59:59.999999+00:00"


def _utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("timezone-aware time required")
    return value.astimezone(timezone.utc)


def _stamp(value):
    return _utc(value).isoformat(timespec="microseconds")


class Runtime:
    """Shared persistent polling and cooldown behavior for trusted runtimes."""
    _runtime_table = "demo_runtime"

    def status(self):
        return self.store.db.execute(
            f"SELECT cursor,cursor_at,phase,not_before FROM {self._runtime_table} WHERE singleton=1"
        ).fetchone()

    def _ready(self, now):
        _, _, phase, until = self.status()
        return phase == "ready" and (until is None or until <= _stamp(now))

    def _cooldown(self, seconds):
        return (_stamp(_utc(self.clock())+timedelta(seconds=seconds))
                if seconds <= MAX_COOLDOWN else FOREVER)

    def _set(self, phase, until=None):
        with self.store.transaction():
            self.store.db.execute(
                f"UPDATE {self._runtime_table} SET phase=?,not_before=? WHERE singleton=1",
                (phase, until))

    def _call(self, method, params):
        # Record the call boundary before possible network I/O. A process
        # interruption leaves an explicit hold rather than losing Retry-After.
        with self.store.transaction():
            if not self._ready(self.clock()):
                raise OSError("Telegram runner on hold")
            self._set("inflight")
        try:
            reply = self.transport(method, params)
        except OSError:
            self._set("ready", self._cooldown(FAILURE_DELAY))
            raise OSError("Telegram request unavailable") from None
        doc = _document(reply)
        if doc is None:
            if isinstance(reply, Reply) and reply.status in (401, 403, 409, 429):
                self._set("held")
            else:
                self._set("ready", self._cooldown(FAILURE_DELAY))
            return reply
        code = doc.get("error_code")
        if reply.status == 429:
            delay = _mapping(doc.get("parameters")).get("retry_after")
            if doc.get("ok") is False and code == 429 and _integer(delay, 1):
                self._set("ready", self._cooldown(delay))
            else:
                self._set("held")
        elif reply.status in (401, 403, 409):
            self._set("held")
        elif reply.status == 200 and doc.get("ok") is True:
            self._set("ready")
            if method == "getUpdates" and doc.get("result") == []:
                self._empty = True
        else:
            self._set("ready", self._cooldown(FAILURE_DELAY))
        return reply

    def _checkpoint(self, cursor):
        self.store.db.execute(
            f"UPDATE {self._runtime_table} SET cursor=?,cursor_at=? WHERE singleton=1",
            (cursor, _stamp(self.clock()) if cursor is not None else None))

    def step(self):
        """One bounded batch, no sleep or hidden retries; caller schedules steps."""
        now = _utc(self.clock())
        if not self._ready(now):
            return ()
        cursor, cursor_at, _, _ = self.status()
        # Telegram may restart update numbering after a week of inactivity.
        # Avoid acknowledging new, lower IDs with a long-abandoned offset.
        if cursor is not None and not (
                timedelta(0) <= now-datetime.fromisoformat(cursor_at) < OFFSET_AGE):
            with self.store.transaction():
                self._checkpoint(None)
            cursor = None
        self._empty = False
        _, results = self.api.poll(cursor, now, timeout=10,
                                   checkpoint=self._checkpoint, limit=self.batch_limit)
        if self._empty and not results:
            with self.store.transaction():
                self._checkpoint(None)
        if any(result.outcome != Outcome.DELIVERED for result in results):
            # Protocol-level errors can occur even after valid HTTP 200.
            # Do not shorten or clear a provider-imposed hold.
            if self._ready(self.clock()):
                self._set("ready", self._cooldown(FAILURE_DELAY))
        if self._ready(self.clock()):
            results += self._reminder()
        return results


class DemoRunner(Runtime):
    """Bind the database to one bot identity and private owner; inject transport.

    The bot identity is its non-secret numeric ID, not its token. A future
    launcher must derive it from the configured token, never from an update.
    """

    def __init__(self, bot, bot_id: int, transport, *, clock=None, batch_limit=MAX_BATCH, admin_bot=None):
        if not _integer(bot_id, 1):
            raise ValueError("invalid bot identity")
        if type(batch_limit) is not int or not 1 <= batch_limit <= MAX_BATCH:
            raise ValueError("invalid batch limit")
        self.batch_limit = batch_limit
        self.bot = bot
        self.store = bot.store
        self.transport = transport
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        if admin_bot is None:
            if isinstance(bot, RoleBot):
                raise ValueError("role runner requires admin")
            self.api = Telegram(bot, self._call)
        else:
            if (not isinstance(bot, RoleBot) or not isinstance(admin_bot, RoleBot)
                    or bot.admin or not admin_bot.admin or bot.admin_id != admin_bot.owner
                    or bot.recipient != str(bot.owner) or admin_bot.recipient != bot.recipient):
                raise ValueError("invalid role handlers")
            self.api = Telegram(bot, self._call, additional_bots=(admin_bot,))
        self._empty = False
        with self.store.transaction():
            if self.store.db.execute("SELECT 1 FROM demo_enrollment").fetchone() is not None:
                raise ValueError("enrollment requires a dedicated role runner")
            existing = self.store.db.execute("SELECT 1 FROM demo_runtime WHERE singleton=1").fetchone()
            binding = self.store.db.execute("SELECT admin FROM demo_role_binding WHERE singleton=1").fetchone()
            expected = None if admin_bot is None else (admin_bot.owner,)
            if existing is not None and binding != expected:
                raise ValueError("demo role binding mismatch")
            self.store.db.execute(
                """INSERT OR IGNORE INTO demo_runtime
                   VALUES (1,?,?,NULL,NULL,'ready',NULL)""", (bot_id, bot.owner))
            identity = self.store.db.execute(
                "SELECT bot_id,owner FROM demo_runtime WHERE singleton=1").fetchone()
            if identity != (bot_id, bot.owner):
                raise ValueError("demo database identity mismatch")
            if existing is None and admin_bot is not None:
                self.store.db.execute("INSERT INTO demo_role_binding VALUES (1,?)", expected)

    def _reminder(self):
        reminder = rem.claim(self.store, str(self.bot.owner), self.clock())
        if reminder is None:
            return ()
        result = self.api.send(Panel(rem.message(reminder)))
        rem.finish(self.store, str(self.bot.owner), reminder, result.outcome)
        return (result,)
