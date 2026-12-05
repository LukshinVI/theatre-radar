import json
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock

from theatre_radar.bot_commands import Target
from theatre_radar.button_bot import ButtonBot, Panel
from theatre_radar.delivery import Outcome
from theatre_radar.storage import Store
from theatre_radar.telegram import Reply, Telegram, classify_send, project


def reply(value, status=200):
    return Reply(status, json.dumps(value).encode())


def message(i=1, user=101, chat=101):
    return {"update_id": i, "message": {"from": {"id": user, "is_bot": False},
            "chat": {"id": chat, "type": "private"}, "text": "/start"}}


def callback(data, i=2):
    return {"update_id": i, "callback_query": {"id": "test", "from": {"id": 101, "is_bot": False},
            "message": {"chat": {"id": 101, "type": "private"}, "date": 123}, "data": data}}


def success():
    return reply({"ok": True, "result": {"message_id": 1, "chat": {"id": 101, "type": "private"}}})


class TelegramTests(unittest.TestCase):
    now = datetime(2026, 12, 5, tzinfo=timezone.utc)

    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.bot = ButtonBot(self.store, (Target("anna", "Анна", "production_id", "mock"),), 101)
        self.transport = Mock()
        self.api = Telegram(self.bot, self.transport)

    def test_poll_private_menu_callback_and_replay(self):
        self.transport.side_effect = [reply({"ok": True, "result": [message(1,202,202),message(2)]}),
                                      success()]
        offset, results = self.api.poll(None,self.now)
        self.assertEqual(offset,3)
        self.assertEqual(results[0].outcome,Outcome.DELIVERED)
        self.assertEqual(self.transport.call_count,2)
        request = self.transport.call_args.args[1]
        self.assertEqual(request["chat_id"],101)
        self.assertNotIn("parse_mode",request)
        data = request["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
        raw = callback(data,3)
        self.transport.reset_mock()
        self.transport.side_effect = [reply({"ok": True,"result":[raw]}),reply({"ok":True,"result":True}),success()]
        offset, results = self.api.poll(3,self.now)
        self.assertEqual(offset,4)
        self.assertEqual(results[0].outcome,Outcome.DELIVERED)
        self.assertEqual([x.args[0] for x in self.transport.call_args_list],
                         ["getUpdates","answerCallbackQuery","sendMessage"])
        self.transport.reset_mock()
        self.transport.side_effect = [reply({"ok":True,"result":[raw]}),reply({"ok":True,"result":True})]
        self.assertEqual(self.api.poll(None,self.now),(4,()))
        self.assertEqual(self.transport.call_count,2)

    def test_projection_rejects_non_private_or_bad_shapes(self):
        for bad in (None, {}, message(user=202), message(chat=202), message(user=True),
                    {"update_id":True,"message":{}}, callback("bad")):
            self.assertIsNone(project(bad,101))
        group = message()
        group["message"]["chat"]["type"] = "group"
        self.assertIsNone(project(group,101))
        forwarded = message()
        forwarded["message"]["forward_origin"] = {}
        self.assertIsNone(project(forwarded,101))
        raw = callback("a"*32)
        raw["callback_query"]["message"]["date"] = 0
        self.assertIsNone(project(raw,101))

    def test_send_outcomes(self):
        self.assertEqual(classify_send(success(),101).outcome,Outcome.DELIVERED)
        for value in (None,Reply(200,b"bad"),Reply(200,b'{"ok":true,"ok":false}'),
                      reply({"ok":True,"result":{}}),success(),reply({"ok":False,"error_code":500},500)):
            self.assertEqual(classify_send(value,202).outcome,Outcome.UNCERTAIN)
        for code in (400,401,403,404):
            self.assertEqual(classify_send(reply({"ok":False,"error_code":code},code),101).outcome,
                             Outcome.REJECTED)
        self.assertEqual(classify_send(reply({"ok":False,"error_code":429,
                                             "parameters":{"retry_after":60}},429),101).retry_after,60)
        self.assertEqual(classify_send(reply({"ok":False,"error_code":429},429),101).outcome,
                         Outcome.UNCERTAIN)
        self.transport.side_effect = TimeoutError("secret")
        self.assertEqual(self.api.send(Panel("demo")).outcome,Outcome.UNCERTAIN)
        self.assertEqual(self.transport.call_count,1)

    def test_invalid_batch_and_stop_after_uncertain_send(self):
        for raw in ([message(2),message(1)],[message(1),message(1)],[{}],[message(0)]):
            self.transport.return_value = reply({"ok":True,"result":raw})
            offset, results = self.api.poll(1,self.now)
            self.assertEqual(offset,1)
            self.assertEqual(results[0].outcome,Outcome.UNCERTAIN)
        self.transport.side_effect = [reply({"ok":True,"result":[message(1),message(2)]}),TimeoutError()]
        offset, results = self.api.poll(1,self.now)
        self.assertEqual(offset,2)
        self.assertEqual(results[0].outcome,Outcome.UNCERTAIN)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM bot_updates").fetchone()[0],1)
        with self.assertRaises(ValueError):
            self.api.poll(-1,self.now)
        with self.assertRaises(ValueError):
            self.api.send(Panel(""))

    def test_explicit_poll_limit(self):
        for value in (0,21,True):
            with self.assertRaises(ValueError):
                self.api.poll(None,self.now,limit=value)
        self.transport.assert_not_called()
        self.transport.return_value = reply({"ok":True,"result":[message(1),message(2)]})
        offset, results = self.api.poll(None,self.now,limit=1)
        self.assertIsNone(offset)
        self.assertEqual(results[0].outcome,Outcome.UNCERTAIN)
        self.assertEqual(self.transport.call_args.args[1]["limit"],1)
