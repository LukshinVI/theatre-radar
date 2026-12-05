import json
import unittest
from datetime import datetime, timedelta, timezone

from tests.loopback_fixture import serve
from theatre_radar.emulator import MAX_BYTES
from theatre_radar.inventory import State, Status, validate
from theatre_radar.loopback import fetch


class LoopbackTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 5, tzinfo=timezone.utc)
        self.key = ("mock", "s1")
        self.headers = {"Content-Type": "application/json"}

    def payload(self, seconds=0, **changes):
        value = {"source": "mock", "performance_id": "s1",
                 "observed_at": (self.now + timedelta(seconds=seconds)).isoformat(),
                 "seats": [{"id": "a", "status": "free", "price_kopecks": 100}],
                 "complete": True, "locks_complete": True,
                 "empty_means_sold_out": True, "layout_revision": "v1"}
        value.update(changes)
        return json.dumps(value).encode()

    def status(self, response):
        with serve(lambda key: response) as port:
            obs = fetch(port, self.key, self.now)
        return validate(obs.snapshot, *self.key, self.now, timedelta(minutes=5)).status

    def test_real_http_success(self):
        self.assertEqual(self.status((200, self.payload(), self.headers)), Status.AVAILABLE)

    def test_statuses_and_no_redirect(self):
        for code, expected in ((202, Status.PENDING), (403, Status.BLOCKED),
                               (429, Status.RATE_LIMITED), (302, Status.ERROR),
                               (503, Status.ERROR)):
            calls = []
            def respond(key):
                calls.append(key)
                return code, b"", {"Location": "/inventory/mock/other"}
            with self.subTest(code=code), serve(respond) as port:
                obs = fetch(port, self.key, self.now)
                self.assertEqual(obs.snapshot.failure, expected)
                self.assertEqual(calls, [self.key])

    def test_invalid_wire(self):
        for body, headers in ((b"{}", self.headers),
                              (self.payload(), {"Content-Type": "text/html"}),
                              (self.payload(), {**self.headers, "Content-Encoding": "gzip"}),
                              (self.payload(), {**self.headers, "Content-Length": "99999"}),
                              (b"x" * (MAX_BYTES + 1), self.headers)):
            with self.subTest(length=len(body), headers=headers):
                self.assertEqual(self.status((200, body, headers)), Status.UNKNOWN)

    def test_failure_recovery(self):
        responses = iter(((200, self.payload(), self.headers), (503, b"", {}),
                          (200, self.payload(2), self.headers),
                          (200, self.payload(3, seats=[]), self.headers),
                          (200, self.payload(4), self.headers)))
        state = State(*self.key)
        with serve(lambda key: next(responses)) as port:
            events = []
            for i in range(5):
                now = self.now + timedelta(seconds=i)
                events.append(state.apply(fetch(port, self.key, now).snapshot, now))
        self.assertEqual(events, [{"a"}, set(), set(), set(), {"a"}])

    def test_connection_refused(self):
        with serve(lambda key: (503, b"", {})) as port:
            pass
        self.assertEqual(fetch(port, self.key, self.now).snapshot.failure, Status.ERROR)

    def test_conflicting_http_framing_is_rejected(self):
        body = self.payload()
        for fields in (
            (("Content-Type", "application/json"), ("Content-Length", str(len(body))),
             ("Content-Length", str(len(body) + 1))),
            (("Content-Type", "application/json"), ("Content-Length", str(len(body))),
             ("Transfer-Encoding", "chunked")),
        ):
            with self.subTest(fields=fields):
                self.assertEqual(self.status((200, body, fields)), Status.UNKNOWN)
