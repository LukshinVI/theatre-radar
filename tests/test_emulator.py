import json
import unittest
from datetime import datetime, timedelta, timezone

from theatre_radar.catalog import Credit, Performance, Production, Subscription, monitoring_plan
from theatre_radar.emulator import Emulator, MAX_BYTES, MAX_SEATS, WireResponse, decode
from theatre_radar.geometry import Confidence, Layout, Position, build_graph
from theatre_radar.inventory import State, Status, validate
from theatre_radar.matching import TicketFilter, find_options


class ProviderFlowTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 5, tzinfo=timezone.utc)
        self.key = ("mock", "s1")

    def wire(self, seconds=0, **changes):
        data = {"source": "mock", "performance_id": "s1",
                "observed_at": (self.now + timedelta(seconds=seconds)).isoformat(),
                "seats": [{"id": "1", "status": "free", "price_kopecks": 100},
                          {"id": "3", "status": "free", "price_kopecks": 120},
                          {"id": "5", "status": "locked", "price_kopecks": 50}],
                "complete": True, "locks_complete": True,
                "empty_means_sold_out": True, "layout_revision": "v1"}
        data.update(changes)
        return WireResponse(200, json.dumps(data).encode())

    def status(self, response):
        obs = decode(response, *self.key, self.now)
        return validate(obs.snapshot, *self.key, self.now, timedelta(minutes=5)).status

    def graph(self, explicit=True):
        seats = tuple(Position(str(i), "stalls", "A", n, n*10, 0)
                      for n, i in enumerate((1, 3, 5)))
        return build_graph(Layout((*self.key, "v1"), seats, True, True, 10,
                                  (("1", "3"), ("3", "5")) if explicit else None))

    def test_failure_matrix(self):
        cases = ((401, Status.BLOCKED), (403, Status.BLOCKED), (429, Status.RATE_LIMITED),
                 (202, Status.PENDING), (302, Status.ERROR), (500, Status.ERROR))
        for code, expected in cases:
            with self.subTest(code=code):
                self.assertEqual(self.status(WireResponse(code)), expected)

    def test_malformed_payloads_fail_closed(self):
        for body in (b"<html>sold out</html>", b"{}", b"null", b"[]",
                     b'{"a":1,"a":2}', b"x"*(MAX_BYTES+1), b"\xff"):
            with self.subTest(length=len(body)):
                self.assertEqual(self.status(WireResponse(200, body)), Status.UNKNOWN)

    def test_contract_drift_and_identity(self):
        for changes in ({"new_key": 1}, {"source": "wrong"}, {"performance_id": "wrong"},
                        {"complete": 1}, {"seats": None}, {"layout_revision": 1},
                        {"observed_at": "bad"}, {"seats": [{"id": "1"}]}):
            with self.subTest(changes=changes):
                self.assertEqual(self.status(self.wire(**changes)), Status.UNKNOWN)

    def test_stale_and_unverified_empty(self):
        self.assertEqual(self.status(self.wire(-301)), Status.UNKNOWN)
        self.assertEqual(self.status(self.wire(seats=[], empty_means_sold_out=False)), Status.UNKNOWN)
        self.assertEqual(self.status(self.wire(seats=[])), Status.SOLD_OUT)

    def test_discovery_to_options_with_shared_check(self):
        production = Production("p1", "t1", "w1", "Synthetic", (Credit("d1", "director"),))
        performance = Performance(*self.key, "p1", self.now+timedelta(days=1))
        subscriptions = (Subscription("a", person_id="d1", role="director"),
                         Subscription("b", theatre_id="t1"))
        plan = monitoring_plan((production,), (performance,), subscriptions, self.now)
        emulator = Emulator({self.key: (self.wire(),)})
        observations = {key: emulator.fetch(key, self.now) for key in plan}
        self.assertEqual(emulator.calls, {self.key: 1})
        self.assertEqual(plan[self.key], {"a", "b"})
        obs = observations[self.key]
        options = find_options(obs, self.key, TicketFilter(2, 120, "confirmed"),
                               self.now, graph=self.graph())
        self.assertEqual(options.groups, (("1", "3"),))
        cheap = find_options(obs, self.key, TicketFilter(max_price_kopecks=100), self.now)
        self.assertEqual(cheap.groups, (("1",),))

    def test_failure_recovery_and_returned_seat(self):
        emulator = Emulator({self.key: (self.wire(), WireResponse(503), self.wire(2),
                                         self.wire(3, seats=[]), self.wire(4))})
        state = State(*self.key)
        events = []
        for seconds in range(5):
            now = self.now + timedelta(seconds=seconds)
            obs = emulator.fetch(self.key, now)
            events.append(state.apply(obs.snapshot, now))
        self.assertEqual(events, [{"1", "3"}, set(), set(), set(), {"1", "3"}])

    def test_revision_and_inference_policy(self):
        obs = decode(self.wire(), *self.key, self.now)
        for graph in (None, self.graph(False)):
            result = find_options(obs, self.key, TicketFilter(2, adjacency="confirmed"),
                                  self.now, graph=graph)
            self.assertEqual(result.groups, ())
        result = find_options(obs, self.key, TicketFilter(2, adjacency="inferred"),
                              self.now, graph=self.graph(False))
        self.assertEqual(result.groups, (("1", "3"),))
        mismatch = decode(self.wire(layout_revision="v2"), *self.key, self.now)
        self.assertEqual(find_options(mismatch, self.key, TicketFilter(2, adjacency="confirmed"),
                                      self.now, graph=self.graph()).reason, "layout_unverified")

    def test_unknown_price_and_sectors(self):
        obs = decode(self.wire(seats=[{"id": "1", "status": "free", "price_kopecks": None}]),
                     *self.key, self.now)
        self.assertEqual(find_options(obs, self.key, TicketFilter(), self.now).groups, (("1",),))
        self.assertEqual(find_options(obs, self.key, TicketFilter(max_price_kopecks=100),
                                      self.now).groups, ())
        filters = TicketFilter(sectors=frozenset({"stalls"}))
        self.assertEqual(find_options(obs, self.key, filters, self.now).groups, ())
        self.assertEqual(find_options(obs, self.key, filters, self.now, graph=self.graph()).groups, (("1",),))

    def test_empty_options_not_sold_out(self):
        obs = decode(self.wire(), *self.key, self.now)
        result = find_options(obs, self.key, TicketFilter(3), self.now)
        self.assertEqual(result.status, Status.AVAILABLE)
        self.assertEqual(result.groups, ())

    def test_invalid_filters(self):
        for args in ({"quantity": 0}, {"quantity": 3, "adjacency": "confirmed"},
                     {"max_price_kopecks": True}, {"adjacency": "unknown"}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                TicketFilter(**args)

    def test_pair_confidence_survives_filtering(self):
        obs = decode(self.wire(), *self.key, self.now)
        for explicit, expected in ((True, Confidence.CONFIRMED), (False, Confidence.INFERRED)):
            result = find_options(obs, self.key, TicketFilter(2, adjacency="inferred"),
                                  self.now, graph=self.graph(explicit))
            self.assertEqual(result.adjacency_confidence, (expected,))

    def test_unknown_occupied_seat_invalidates_layout_binding(self):
        obs = decode(self.wire(seats=[{"id": "1", "status": "free", "price_kopecks": 100},
                                      {"id": "3", "status": "free", "price_kopecks": 100},
                                      {"id": "other", "status": "sold", "price_kopecks": 100}]),
                     *self.key, self.now)
        result = find_options(obs, self.key, TicketFilter(2, adjacency="confirmed"),
                              self.now, graph=self.graph())
        self.assertEqual(result.reason, "layout_unverified")

    def test_wire_resource_and_identifier_limits(self):
        seat = {"id": "a", "status": "free", "price_kopecks": 100}
        cases = (
            self.wire(seats=[seat] * (MAX_SEATS + 1)),
            self.wire(seats=[{**seat, "id": "x"*257}]),
            self.wire(seats=[{**seat, "id": "a\nforged-log"}]),
            self.wire(layout_revision="v\x00"),
            WireResponse(200, b"["*5000 + b"]"*5000),
        )
        for response in cases:
            with self.subTest(length=len(response.body)):
                self.assertLessEqual(len(response.body), MAX_BYTES)
                self.assertEqual(self.status(response), Status.UNKNOWN)
