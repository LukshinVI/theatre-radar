"""Synthetic fixtures shaped after the observed aggregate summary."""
import json
import unittest
from datetime import datetime, timezone

from theatre_radar.ubs_summary import MAX_BODY, decode_summary


class SummaryTests(unittest.TestCase):
    now = datetime(2026, 12, 5, tzinfo=timezone.utc)

    def item(self, i=101, **changes):
        return {"id": i, "salesAvailable": False, "salesStatus": "sold_out",
                "totalSeatsCount": 200, "availableSeatsCount": 0,
                "fewSeatsLeft": False, "showSeatsLeftCount": False,
                "ticketNotificationAvailable": False, **changes}

    def decode(self, value, ids=("101",), code=200, now=None):
        return decode_summary(code, json.dumps(value).encode(), ids, now or self.now)

    def test_batch_and_receipt_time(self):
        rows = self.decode({"102": self.item(102), "101": self.item()}, ("101", "102"))
        self.assertEqual([r.event_id for r in rows], ["101", "102"])
        self.assertTrue(all(r.reports_sold_out and r.received_at == self.now for r in rows))

    def test_hypothetical_positive_is_not_sold_out(self):
        rows = self.decode({"101": self.item(salesAvailable=True,
                          salesStatus="synthetic_positive", availableSeatsCount=2)})
        self.assertEqual(rows[0].available_seats, 2)
        self.assertFalse(rows[0].reports_sold_out)
        self.assertFalse(rows[0].reports_available)

    def test_observed_available_and_mixed_batch(self):
        rows = self.decode({"101": self.item(), "102": self.item(102,
                          salesAvailable=True, salesStatus="available", availableSeatsCount=42)},
                           ("101", "102"))
        self.assertFalse(rows[0].reports_available)
        self.assertTrue(rows[1].reports_available)
        self.assertFalse(rows[1].reports_sold_out)
        for item in (self.item(salesStatus="available", availableSeatsCount=2),
                     self.item(salesStatus="available", salesAvailable=True)):
            self.assertIsNone(self.decode({"101": item}))

    def test_missing_extra_or_invalid_identity(self):
        for value in ({}, {"101": self.item(102)},
                      {"101": self.item(), "102": self.item(102)}, {"101": []}, []):
            self.assertIsNone(self.decode(value))
        self.assertIsNone(self.decode({"101": self.item()}, ("101", "101")))

    def test_bad_types_and_contradictions(self):
        for changes in ({"id": True}, {"salesAvailable": True},
                        {"availableSeatsCount": 1}, {"availableSeatsCount": -1},
                        {"totalSeatsCount": True}, {"availableSeatsCount": 201},
                        {"salesStatus": None}, {"salesStatus": "bad\n"},
                        {"fewSeatsLeft": 0}, {"unknown": 1}):
            self.assertIsNone(self.decode({"101": self.item(**changes)}))
        item = self.item()
        del item["salesStatus"]
        self.assertIsNone(self.decode({"101": item}))

    def test_bad_transport_and_wire(self):
        for code in (403, 429, 500, 302):
            self.assertIsNone(self.decode({"101": self.item()}, code=code))
        for body in (b"{}", b"<html>", b"\xff", b"x"*(MAX_BODY+1),
                     b'{"101":{},"101":{}}', b"["*5000+b"]"*5000):
            self.assertIsNone(decode_summary(200, body, ("101",), self.now))

    def test_invalid_request_and_timestamp(self):
        value = {"101": self.item()}
        for ids in ((), ("0",), ("abc",), ("01",), (101,), ("1"*13,),
                    tuple(str(i) for i in range(1, 102))):
            self.assertIsNone(self.decode(value, ids))
        self.assertIsNone(self.decode(value, now=self.now.replace(tzinfo=None)))
