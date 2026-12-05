import json
import unittest
from datetime import datetime, timedelta, timezone

from theatre_radar.ubs_adapter import MalyAdapter, Response, SourceFailure, discover_ids
from theatre_radar.ubs_summary import EventSummary
from tests import test_ubs_scheme


class AdapterTests(unittest.TestCase):
    now = datetime(2026, 12, 5, tzinfo=timezone.utc)

    def test_discovery_deduplicates_without_guessing_metadata(self):
        html = b'<a data-hwm-event-id="102"></a><a data-hwm-event-id="101"></a><a data-hwm-event-id="102">'
        self.assertEqual(discover_ids(html), ("101", "102"))
        for bad in (b"<html>sold out</html>", b"\xff", b"x"*2000001,
                    b'<a data-hwm-event-id="0">', b'<a data-hwm-event-id="1" data-hwm-event-id="2">'):
            self.assertIsNone(discover_ids(bad))
        self.assertIsNone(discover_ids(b"".join(
            ('<a data-hwm-event-id="%s">' % i).encode() for i in range(1, 102))))

    def test_full_request_chain_and_only_positive_scheme(self):
        requests = []
        def item(i, available):
            return dict(id=i, salesAvailable=bool(available),
                        salesStatus="available" if available else "sold_out",
                        totalSeatsCount=4, availableSeatsCount=available, fewSeatsLeft=False,
                        showSeatsLeftCount=False, ticketNotificationAvailable=False)
        responses = iter((
            Response(200, "text/html", b'<a data-hwm-event-id="101"><a data-hwm-event-id="102">', self.now),
            Response(200, "application/json", json.dumps({"101":item(101,2),"102":item(102,0)}).encode(), self.now),
            Response(200, "application/json", json.dumps(test_ubs_scheme.SchemeTests().fixture()).encode(),
                     self.now+timedelta(seconds=1))))
        def transport(plan):
            requests.append(plan)
            return next(responses)
        adapter = MalyAdapter(transport)
        ids = adapter.discover("536")
        summaries = adapter.summaries("536", ids)
        with self.assertRaises(ValueError):
            adapter.scheme(summaries[1])
        capture = adapter.scheme(summaries[0])
        self.assertEqual(capture.event_id, "101")
        self.assertEqual(capture.scheme.reported_free_count, 2)
        self.assertEqual([p.method for p in requests], ["GET", "POST", "GET"])
        self.assertTrue(requests[0].url.endswith("performance_id=536"))
        self.assertEqual(json.loads(requests[1].body), {"ids":["101","102"]})
        self.assertTrue(requests[2].url.endswith("scheme?id=101"))

    def test_bad_requests_do_not_touch_transport(self):
        adapter = MalyAdapter(lambda p: self.fail("unexpected call"))
        for bad in ("0", "abc", "1&x=2", None, "01"):
            with self.assertRaises(ValueError):
                adapter.discover(bad)
        for events in ((), ("1","1"), ("bad",), ["1"]):
            with self.assertRaises(ValueError):
                adapter.summaries("1", events)

    def test_transport_errors_and_unknown_not_empty(self):
        for response in (None, Response(403,"text/html",b"",self.now),
                         Response(429,"text/html",b"",self.now),
                         Response(200,"application/json",b"{}",self.now),
                         Response(200,"text/html",b"x"*2000001,self.now),
                         Response(200,"text/html",b"",self.now.replace(tzinfo=None)),
                         Response(200,"text/html",b"",self.now)):
            with self.assertRaises(SourceFailure):
                MalyAdapter(lambda p: response).discover("1")
        adapter = MalyAdapter(lambda p: Response(200,"application/json",b"{}",self.now))
        with self.assertRaises(SourceFailure):
            adapter.summaries("1", ("101",))
        with self.assertRaises(SourceFailure):
            adapter.scheme(EventSummary("101",self.now,True,"available",4,2))
