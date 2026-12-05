"""Dynamic, single-poller enrolled demo; all traffic is injected."""
from dataclasses import replace
from datetime import datetime, timezone

from theatre_radar import reminder_history as history, sales_reminders as rem
from theatre_radar.button_bot import Panel
from theatre_radar.demo_runner import Runtime
from theatre_radar.enrollment import Enrollment
from theatre_radar.role_bot import EnrolledBot
from theatre_radar.telegram import Telegram, _integer, _mapping, project
from theatre_radar.telegram_http import TelegramHTTPS


class EnrolledTransport:
    """Fixed Telegram origin and current persisted allowlist on every send."""
    def __init__(self, token, policy):
        self.policy = policy
        self.token = token
        self.admin_api = TelegramHTTPS(token, policy.admin)

    def __call__(self, method, params):
        if method in ("getUpdates", "answerCallbackQuery"):
            return self.admin_api(method, params)
        if method == "sendMessage" and isinstance(params, dict):
            owner = params.get("chat_id")
            if _integer(owner, 1) and owner in (self.policy.admin, self.policy.state().recipient):
                api = self.admin_api if owner == self.policy.admin else TelegramHTTPS(self.token, owner)
                return api(method, params)
        raise ValueError("enrolled transport denied")


class EnrolledTelegram(Telegram):
    def __init__(self, policy, targets, transport):
        self.policy = policy
        self.targets = targets
        super().__init__(EnrolledBot(policy, targets, policy.admin), transport)

    def _allowed(self, owner):
        return _integer(owner, 1) and owner in (self.policy.admin, self.policy.state().recipient)

    def _dispatch(self, raw, now):
        for owner in (self.policy.admin, self.policy.state().recipient):
            if owner is None:
                continue
            projected = project(raw, owner)
            if projected is not None:
                update, callback_id = projected
                # Never place invitation text in a screen draft.
                if update.text is not None and update.text.startswith("/join"):
                    return owner, None, None
                bot = EnrolledBot(self.policy, self.targets, owner)
                return owner, callback_id, bot.handle(update, now)
        # Unknown identities may only redeem a valid private invitation.
        # project verifies sender/chat equality, human sender and message shape.
        sender = _mapping(_mapping(_mapping(raw).get("message")).get("from")).get("id")
        projected = project(raw, sender)
        if projected is None or not self.policy.redeem(projected[0], now):
            return None
        update = projected[0]
        bot = EnrolledBot(self.policy, self.targets, update.sender)
        return update.sender, None, bot.handle(replace(update, text="/start"), now)


class EnrolledRunner(Runtime):
    """Reuse durable rate limits, cursor and crash holds with dynamic enrollment.

    Requires the same exclusive state lock as the legacy runner. No network
    call during initialization. The database is bound by Enrollment.
    """
    _runtime_table = "enrollment_runtime"

    def __init__(self, store, targets, bot_id, admin, transport, *, clock=None):
        self.store = store
        self.policy = Enrollment(store, bot_id, admin)
        self.transport = transport
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.batch_limit = 1
        self.api = EnrolledTelegram(self.policy, targets, self._call)
        self._empty = False
        with store.transaction():
            store.db.execute("INSERT OR IGNORE INTO enrollment_runtime VALUES (1,NULL,NULL,'ready',NULL)")
            store.db.execute(
                "UPDATE sale_reminders SET phase='uncertain' WHERE calendar_owner=? AND phase='sending'",
                (self.policy.calendar_owner,))

    def _call(self, method, params):
        if method == "sendMessage" and not self.api._allowed(params.get("chat_id")):
            raise ValueError("recipient no longer authorized")
        return super()._call(method, params)

    def _reminder(self):
        recipient = self.policy.state().recipient
        if recipient is None:
            return ()
        owner = str(recipient)
        calendar_owner = self.policy.calendar_owner
        with self.store.transaction():
            now = self.clock()
            reminder = rem.claim(self.store, owner, now, calendar_owner=calendar_owner)
            if reminder is None:
                return ()
            attempt = history.begin(self.store, owner, reminder, now)
        result = self.api.send(Panel(rem.message(reminder)), owner=recipient)
        with self.store.transaction():
            if not rem.finish(self.store, owner, reminder, result.outcome, calendar_owner=calendar_owner):
                raise RuntimeError("missing reminder claim")
            history.finish(self.store, owner, attempt, result.outcome)
        return (result,)
