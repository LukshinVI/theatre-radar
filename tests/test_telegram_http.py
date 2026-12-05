import io
import json
import subprocess
import unittest
from email.message import Message
from unittest.mock import Mock, patch

from theatre_radar.telegram import Reply
from theatre_radar.telegram_http import (DEADLINE, HOST, MAX_RESPONSE, TelegramHTTPS,
                                       _exchange, _worker)

TOKEN = "12345:" + "x"*35  # synthetic only
POLL = {"limit": 20, "timeout": 10, "allowed_updates": ["message","callback_query"]}


class Response(io.BytesIO):
    def __init__(self, data=b'{"ok":true}', status=200, headers=()):
        super().__init__(data)
        self.status = status
        self.headers = Message()
        self.headers["Content-Type"] = "application/json"
        for key, value in headers:
            self.headers[key] = value

    def getheader(self, name, default=None):
        return self.headers.get(name, default)


class HttpTests(unittest.TestCase):
    def setUp(self):
        proxy = patch("theatre_radar.telegram_http.getproxies", return_value={})
        self.proxy = proxy.start()
        self.addCleanup(proxy.stop)

    def test_fixed_origin_verified_tls_and_one_request(self):
        response = Response(headers=[("Content-Length","11")])
        conn = Mock()
        conn.getresponse.return_value = response
        with patch("theatre_radar.telegram_http.http.client.HTTPSConnection", return_value=conn) as factory:
            status, body = _exchange(TOKEN, 101, "getUpdates", POLL)
        self.assertEqual((status,body),(200,b'{"ok":true}'))
        self.assertEqual(factory.call_args.args,(HOST,443))
        self.assertTrue(factory.call_args.kwargs["context"].check_hostname)
        self.assertEqual(conn.request.call_args.args,("POST","/bot"+TOKEN+"/getUpdates"))
        self.assertEqual(json.loads(conn.request.call_args.kwargs["body"]),POLL)
        conn.request.assert_called_once()
        conn.close.assert_called_once()

    def test_no_redirect_or_invalid_framing(self):
        for response in (Response(status=302), Response(headers=[("Content-Encoding","gzip")]),
                         Response(headers=[("Content-Length","2")]),
                         Response(headers=[("Content-Length","99999999")]),
                         Response(headers=[("Content-Length","11"),("Content-Length","11")]),
                         Response(headers=[("Transfer-Encoding","gzip")]),
                         Response(headers=[("Transfer-Encoding","chunked"),("Content-Length","11")]),
                         Response(b"x"*(MAX_RESPONSE+1))):
            with self.subTest(status=response.status):
                conn = Mock()
                conn.getresponse.return_value = response
                with self.assertRaises(OSError):
                    _exchange(TOKEN,101,"getUpdates",POLL,connection=conn)
                conn.request.assert_called_once()
                conn.close.assert_called_once()

    def test_input_gate_and_proxy(self):
        conn = Mock()
        for token, owner, method, params in (
                ("invalid",101,"getUpdates",POLL),(TOKEN,True,"getUpdates",POLL),
                (TOKEN,101,"getMe",{}),(TOKEN,101,"sendMessage",{"chat_id":202,"text":"x"}),
                (TOKEN,101,"getUpdates",dict(POLL,offset=-1)),
                (TOKEN,101,"getUpdates",dict(POLL,timeout=11)),
                (TOKEN,101,"answerCallbackQuery",{"callback_query_id":""})):
            with self.assertRaises(ValueError):
                _exchange(token,owner,method,params,connection=conn)
        self.proxy.return_value = {"https":"http://private.invalid"}
        with self.assertRaises(OSError):
            _exchange(TOKEN,101,"getUpdates",POLL,connection=conn)
        conn.request.assert_not_called()

    def test_worker_deadline_secret_and_response(self):
        transport = TelegramHTTPS(TOKEN,101)
        with patch("theatre_radar.telegram_http.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([],0,b"429\n{}",b"")
            self.assertEqual(transport("getUpdates",POLL),Reply(429,b"{}"))
            args = run.call_args.args[0]
            self.assertNotIn(TOKEN,str(args))
            self.assertEqual(run.call_args.kwargs["timeout"],DEADLINE)
            self.assertEqual(run.call_args.kwargs["stderr"],subprocess.DEVNULL)
            self.assertEqual(json.loads(run.call_args.kwargs["input"])[0],TOKEN)
            run.side_effect = subprocess.TimeoutExpired(args,DEADLINE)
            with self.assertRaisesRegex(OSError,"transport unavailable"):
                transport("getUpdates",POLL)
            run.side_effect = None
            for code, output in ((1,b""),(0,b"bad"),(0,b"999\n{}"),
                                 (0,b"200\n"+b"x"*(MAX_RESPONSE+1))):
                run.return_value = subprocess.CompletedProcess([],code,output,b"")
                with self.assertRaises(OSError):
                    transport("getUpdates",POLL)

    def test_worker_stdin_stdout_and_sanitized_failure(self):
        raw = json.dumps([TOKEN,101,"getUpdates",POLL]).encode("ascii")
        stdin, stdout = Mock(), Mock()
        stdin.buffer = io.BytesIO(raw)
        stdout.buffer = io.BytesIO()
        with patch("theatre_radar.telegram_http.sys.stdin",stdin), \
             patch("theatre_radar.telegram_http.sys.stdout",stdout), \
             patch("theatre_radar.telegram_http._exchange",return_value=(200,b"{}")) as exchange:
            self.assertEqual(_worker(),0)
            self.assertEqual(stdout.buffer.getvalue(),b"200\n{}")
            exchange.assert_called_once_with(TOKEN,101,"getUpdates",POLL)
            stdin.buffer = io.BytesIO(raw)
            exchange.side_effect = RuntimeError(TOKEN)
            self.assertEqual(_worker(),1)
            self.assertNotIn(TOKEN.encode(),stdout.buffer.getvalue())
            stdin.buffer = io.BytesIO(b"{}")
            self.assertEqual(_worker(),1)

    def test_invalid_denial_body_preserves_status(self):
        for code in (401,403,409,429):
            conn = Mock()
            conn.getresponse.return_value = Response(status=code,headers=[("Content-Length","2")])
            self.assertEqual(_exchange(TOKEN,101,"getUpdates",POLL,connection=conn),(code,b""))
            conn.close.assert_called_once()
