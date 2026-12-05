"""Telegram Bot API boundary for the private demo.

No default HTTP transport. The injected callable must be trusted, authenticate
the Telegram connection, enforce a deadline and never log secrets. This module
does not contact ticket providers.
"""
from dataclasses import dataclass
from datetime import datetime
import json
import re
from typing import Callable

from theatre_radar.button_bot import ButtonBot, Panel, Update
from theatre_radar.delivery import Outcome

MAX_BODY = 2_000_000
MAX_BATCH = 20
CALLBACK = re.compile(r"[a-f0-9]{32}\Z")


@dataclass(frozen=True)
class Reply:
    status: int
    body: bytes


@dataclass(frozen=True)
class Result:
    outcome: Outcome
    retry_after: int | None = None


Transport = Callable[[str, dict], Reply]


def _integer(value, minimum=0):
    return type(value) is int and minimum <= value < 2**63


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _document(reply):
    if (not isinstance(reply, Reply) or type(reply.status) is not int
            or not isinstance(reply.body, bytes) or len(reply.body) > MAX_BODY):
        return None
    try:
        value = json.loads(reply.body.decode("utf-8"), object_pairs_hook=_unique)
        return value if isinstance(value, dict) else None
    except (ValueError, RecursionError):
        return None


def _mapping(value):
    return value if isinstance(value, dict) else {}


def project(raw, owner):
    """Project only a trusted Telegram update addressed to the configured owner.

    Returns the optional callback query ID separately for acknowledgement.
    Inline-mode, group, inaccessible-message and forwarded message forms are
    not accepted. The owner is configured locally, not derived from raw input.
    """
    if not isinstance(raw, dict) or not _integer(raw.get("update_id")):
        return None
    if ("message" in raw) == ("callback_query" in raw):
        return None
    callback_id, text, callback = None, None, None
    if "message" in raw:
        message = _mapping(raw["message"])
        sender = _mapping(message.get("from"))
        text = message.get("text")
        if (not isinstance(text, str) or not 1 <= len(text) <= 1000
                or "forward_origin" in message or "sender_chat" in message):
            return None
    else:
        query = _mapping(raw["callback_query"])
        sender = _mapping(query.get("from"))
        message = _mapping(query.get("message"))
        callback_id, callback = query.get("id"), query.get("data")
        if (not isinstance(callback_id, str) or not 1 <= len(callback_id) <= 128
                or not callback_id.isascii() or not callback_id.isprintable()
                or not isinstance(callback, str) or not CALLBACK.fullmatch(callback)
                or "inline_message_id" in query or not _integer(message.get("date"), 1)):
            return None
    chat = _mapping(message.get("chat"))
    if (not _integer(owner, 1) or not _integer(sender.get("id"), 1)
            or not _integer(chat.get("id"), 1) or sender["id"] != owner
            or chat["id"] != owner or chat.get("type") != "private"
            or sender.get("is_bot") is not False):
        return None
    return Update(raw["update_id"], owner, owner, "private", text, callback), callback_id


def panel_request(owner: int, panel: Panel) -> dict:
    if (not _integer(owner, 1) or not isinstance(panel, Panel)
            or not isinstance(panel.text, str) or not 1 <= len(panel.text) <= 4096
            or len(panel.buttons) > 20):
        raise ValueError("invalid panel")
    rows = []
    for button in panel.buttons:
        if (not isinstance(button.label, str) or not 1 <= len(button.label) <= 160
                or not isinstance(button.data, str) or not CALLBACK.fullmatch(button.data)):
            raise ValueError("invalid button")
        rows.append([{"text": button.label, "callback_data": button.data}])
    request = {"chat_id": owner, "text": panel.text,
               "link_preview_options": {"is_disabled": True}}
    if rows:
        request["reply_markup"] = {"inline_keyboard": rows}
    return request


def classify_send(reply: Reply, owner: int) -> Result:
    """Only explicit, well-formed Telegram responses prove acceptance/rejection."""
    doc = _document(reply)
    if doc is None:
        return Result(Outcome.UNCERTAIN)
    if reply.status == 200 and doc.get("ok") is True:
        message = _mapping(doc.get("result"))
        chat = _mapping(message.get("chat"))
        if (_integer(message.get("message_id"), 1)
                and _integer(chat.get("id"), 1) and chat["id"] == owner
                and chat.get("type") == "private"):
            return Result(Outcome.DELIVERED)
    if doc.get("ok") is False and type(doc.get("error_code")) is int:
        code = doc["error_code"]
        if reply.status == code == 429:
            delay = _mapping(doc.get("parameters")).get("retry_after")
            if _integer(delay, 1):
                return Result(Outcome.RATE_LIMITED, delay)
        if reply.status == code and code in (400, 401, 403, 404):
            return Result(Outcome.REJECTED)
    return Result(Outcome.UNCERTAIN)


class Telegram:
    """One bounded batch, one configured recipient, no automatic network retries."""

    def __init__(self, bot: ButtonBot, transport: Transport, *, additional_bots=()):
        bots = (bot, *additional_bots)
        if (len(bots) > 2 or any(not isinstance(b, ButtonBot) or b.store is not bot.store for b in bots)
                or len({b.owner for b in bots}) != len(bots)):
            raise ValueError("invalid Telegram handlers")
        self.bots = {b.owner: b for b in bots}
        self.bot = bot
        self.transport = transport

    def _call(self, method, params):
        try:
            return self.transport(method, params)
        except (OSError, TimeoutError):
            return None

    def _allowed(self, owner):
        return _integer(owner, 1) and owner in self.bots

    def _dispatch(self, item, now):
        projected = next((p for owner in self.bots if (p := project(item, owner)) is not None), None)
        if projected is None:
            return None
        update, callback_id = projected
        handler = self.bots[update.sender]
        return handler.owner, callback_id, handler.handle(update, now)

    def send(self, panel: Panel, *, owner=None) -> Result:
        owner = self.bot.owner if owner is None else owner
        if not self._allowed(owner):
            raise ValueError("recipient not authorized")
        reply = self._call("sendMessage", panel_request(owner, panel))
        return classify_send(reply, owner)

    def poll(self, offset: int | None, now: datetime, *, timeout: int = 0, checkpoint=None, limit: int = MAX_BATCH):
        """Return (next_offset, send_results). Caller owns durable cursor/cooldown.

        Process trusted sorted unique updates. Advance only after local handler
        commits; duplicate callbacks may be acknowledged without reapplying them.
        Stop on any outbound failure; no retry of a possibly accepted message.
        """
        if offset is not None and not _integer(offset):
            raise ValueError("invalid offset")
        if type(timeout) is not int or not 0 <= timeout <= 10:
            raise ValueError("invalid poll timeout")
        if type(limit) is not int or not 1 <= limit <= MAX_BATCH:
            raise ValueError("invalid batch limit")
        params = {"limit": limit, "timeout": timeout,
                  "allowed_updates": ["message", "callback_query"]}
        if offset is not None:
            params["offset"] = offset
        reply = self._call("getUpdates", params)
        doc = _document(reply)
        if (doc is None or reply.status != 200 or doc.get("ok") is not True
                or not isinstance(doc.get("result"), list)
                or len(doc["result"]) > limit):
            return offset, (Result(Outcome.UNCERTAIN),)
        raw = doc["result"]
        ids = [x.get("update_id") if isinstance(x, dict) else None for x in raw]
        if (not all(_integer(i) and i < 2**63-1 for i in ids)
                or ids != sorted(set(ids)) or (offset is not None and ids and ids[0] < offset)):
            return offset, (Result(Outcome.UNCERTAIN),)
        results = []
        for item, identity in zip(raw, ids):
            offset = identity+1
            if checkpoint is None:
                dispatched = self._dispatch(item, now)
            else:
                with self.bot.store.transaction():
                    dispatched = self._dispatch(item, now)
                    checkpoint(offset)
            if dispatched is None:
                continue
            owner, callback_id, panel = dispatched
            if callback_id is not None:
                ack = self._call("answerCallbackQuery", {"callback_query_id": callback_id})
                answer = _document(ack)
                if (answer is None or ack.status != 200 or answer.get("ok") is not True
                        or answer.get("result") is not True):
                    results.append(Result(Outcome.UNCERTAIN))
                    break
            if panel is not None:
                result = self.send(panel, owner=owner)
                results.append(result)
                if result.outcome != Outcome.DELIVERED:
                    break
        return offset, tuple(results)
