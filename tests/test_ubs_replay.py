import json
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from theatre_radar.ubs_replay import bind_capture, compare_captures, layout_fingerprint
from theatre_radar.ubs_summary import EventSummary
from tests import test_ubs_scheme


class ReplayTests(unittest.TestCase):
    now = datetime(2026, 12, 5, tzinfo=timezone.utc)

    def setUp(self):
        self.data = test_ubs_scheme.SchemeTests().fixture()
        self.summary = EventSummary("101", self.now, True, "available", 4, 2)

    def bind(self, data=None, *, source="mock", event="101", summary=None, offset=0, status=200):
        return bind_capture(source, event, summary or self.summary, status,
                            json.dumps(self.data if data is None else data).encode(),
                            self.now + timedelta(seconds=offset))

    def test_return_and_price_changes(self):
        first = self.bind()
        self.data["seats"][2]["unavailable"] = 0
        self.data["priceAreaSummary"][0]["available"] = 3
        self.data["seats"][0]["price"] = 2000
        self.data["seats"][0]["priceAreaId"] = 5
        self.data["priceAreaSummary"][0].update(total=2, available=2)
        self.data["priceAreaSummary"].append(dict(id=5, price=2000, total=1, available=1))
        second = self.bind(offset=1)
        changes = compare_captures(first, second)
        self.assertEqual(changes.returned, {3})
        self.assertEqual(changes.price_changed, {1})
        self.assertFalse(changes.unavailable)
        self.assertEqual(first.layout_digest, second.layout_digest)

    def test_layout_order_independence_and_change(self):
        first = self.bind()
        self.data["seats"].reverse()
        second = self.bind(offset=1)
        self.assertEqual(first.layout_digest, second.layout_digest)
        self.assertFalse(compare_captures(first, second).returned)
        self.data["seats"][0]["pos_x"] += 1
        self.assertIsNone(compare_captures(first, self.bind(offset=2)))

    def test_binding_and_time_rejection(self):
        for kwargs in ({"event": "102"}, {"source": ""}, {"offset": -1},
                       {"offset": 301}, {"status": 403},
                       {"summary": replace(self.summary, total_seats=5)},
                       {"summary": replace(self.summary, sales_available=False)},
                       {"summary": replace(self.summary, received_at=self.now.replace(tzinfo=None))}):
            self.assertIsNone(self.bind(**kwargs), kwargs)
        first = self.bind()
        self.assertIsNone(compare_captures(first, first))
        self.assertIsNone(compare_captures(first, self.bind(source="other", offset=1)))
        self.assertIsNone(compare_captures(first, replace(first, received_at=self.now+timedelta(seconds=1),
                                                        event_id="other")))
        self.assertEqual(layout_fingerprint(first.scheme), first.layout_digest)

    def test_unavailable_and_special_change(self):
        first = self.bind()
        self.data["seats"][0].update(unavailable=1, wheelchair=1)
        self.data["priceAreaSummary"][0]["available"] = 1
        changes = compare_captures(first, self.bind(offset=1))
        self.assertEqual(changes.unavailable, {1})
        self.assertEqual(changes.special_changed, {1})
        self.assertFalse(changes.returned)
