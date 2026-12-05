"""Offline one-recipient enrollment policy; caller authenticates Telegram updates."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import re
import secrets

from theatre_radar.button_bot import Update

ENROLLMENT_SCHEMA = (
    """CREATE TABLE demo_enrollment (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        bot_id INTEGER NOT NULL, admin INTEGER NOT NULL,
        recipient INTEGER, revision INTEGER NOT NULL,
        digest TEXT, expires TEXT,
        CHECK((digest IS NULL) = (expires IS NULL)),
        CHECK(recipient IS NULL OR (recipient != admin AND digest IS NULL)))""",
)
LIFETIME = timedelta(minutes=30)
CODE = re.compile(r"[a-f0-9]{32}\Z")


def _identity(value):
    return type(value) is int and 1 <= value < 2**63


def _utc(now):
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("timezone-aware time required")
    return now.astimezone(timezone.utc)


def _digest(code):
    return hashlib.sha256(code.encode("ascii")).hexdigest()


@dataclass(frozen=True)
class EnrollmentState:
    recipient: int | None
    revision: int
    invitation_expires: datetime | None


class Enrollment:
    """Trusted local admin/bot binding, independent of the legacy runner."""

    def __init__(self, store, bot_id, admin):
        if not _identity(bot_id) or not _identity(admin):
            raise ValueError("invalid enrollment identity")
        self.store = store
        self.admin = admin
        with store.transaction():
            if store.db.execute("SELECT 1 FROM demo_runtime").fetchone() is not None:
                raise ValueError("existing runtime requires explicit migration")
            store.db.execute(
                """INSERT OR IGNORE INTO demo_enrollment
                   VALUES (1,?,?,NULL,1,NULL,NULL)""", (bot_id, admin))
            if store.db.execute("SELECT bot_id,admin FROM demo_enrollment").fetchone() != (bot_id, admin):
                raise ValueError("enrollment identity mismatch")

    def _row(self):
        return self.store.db.execute(
            "SELECT recipient,revision,digest,expires FROM demo_enrollment WHERE singleton=1"
        ).fetchone()

    def state(self):
        recipient, revision, _, expires = self._row()
        return EnrollmentState(recipient, revision, datetime.fromisoformat(expires) if expires else None)

    def _authorize(self, actor, revision):
        if not _identity(actor) or actor != self.admin:
            raise PermissionError("administrator required")
        if type(revision) is not int or revision != self.state().revision:
            raise ValueError("stale enrollment revision")

    def issue(self, actor, revision, now):
        now = _utc(now)
        with self.store.transaction():
            self._authorize(actor, revision)
            if self.state().recipient is not None:
                raise ValueError("recipient already enrolled")
            code = secrets.token_hex(16)
            self.store.db.execute(
                """UPDATE demo_enrollment SET digest=?,expires=?,revision=revision+1
                   WHERE singleton=1""", (_digest(code), (now+LIFETIME).isoformat()))
            return code

    def redeem(self, update, now):
        """Accept only a trusted private /join command, without persisting its text."""
        now = _utc(now)
        if (not isinstance(update, Update) or not _identity(update.sender)
                or not _identity(update.chat) or update.chat != update.sender
                or update.sender == self.admin or update.chat_type != "private"
                or type(update.id) is not int or not 0 <= update.id < 2**63-1
                or update.callback is not None or not isinstance(update.text, str)
                or len(update.text) != 38 or not update.text.startswith("/join ")):
            return False
        code = update.text[6:]
        if not CODE.fullmatch(code):
            return False
        with self.store.transaction():
            recipient, _, digest, expires = self._row()
            if (recipient is not None or digest is None or now >= datetime.fromisoformat(expires)
                    or not hmac.compare_digest(digest, _digest(code))):
                return False
            self.store.db.execute(
                """UPDATE demo_enrollment SET recipient=?,digest=NULL,expires=NULL,
                   revision=revision+1 WHERE singleton=1""", (update.sender,))
            # A previously revoked identity must never recover an old screen.
            self.store.db.execute("DELETE FROM bot_sessions WHERE owner IN (?,?)",
                                  (str(self.admin), str(update.sender)))
            return True

    def revoke(self, actor, revision):
        """Invalidate the invitation and recipient slot, preserving private history.

        Delivery suppression still requires the future runner to consult this
        policy on every send. Pending legacy reminder rows are disabled as a
        defensive measure, not as a substitute for that integration.
        """
        with self.store.transaction():
            self._authorize(actor, revision)
            recipient = self.state().recipient
            self.store.db.execute(
                """UPDATE demo_enrollment SET recipient=NULL,digest=NULL,expires=NULL,
                   revision=revision+1 WHERE singleton=1""")
            self.store.db.execute("DELETE FROM bot_sessions WHERE owner=?", (str(self.admin),))
            if recipient is not None:
                owner = str(recipient)
                self.store.db.execute("DELETE FROM bot_sessions WHERE owner=?", (owner,))
                self.store.db.execute(
                    """UPDATE sale_reminders SET phase=CASE WHEN phase='sending'
                       THEN 'uncertain' ELSE 'disabled' END
                       WHERE owner=? AND phase IN ('pending','sending')""", (owner,))

    @property
    def calendar_owner(self):
        """Stable namespace for future shared-calendar integration."""
        return "calendar:"+str(self.admin)
