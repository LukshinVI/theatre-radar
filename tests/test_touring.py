import unittest
from datetime import datetime, timedelta, timezone

from theatre_radar.catalog import Performance, Production, Subscription, monitoring_plan


class TouringTests(unittest.TestCase):
    def test_performance_city_overrides_production_and_cache(self):
        now = datetime(2026, 12, 5, tzinfo=timezone.utc)
        prod = Production("p", "t", "w", "Play", city="moscow")
        home = Performance("mock", "1", "p", now+timedelta(days=1))
        tour = Performance("mock", "2", "p", now+timedelta(days=2), city="tour")
        subs = (Subscription("home", city="moscow"),
                Subscription("tour", city="tour"), Subscription("all", production_id="p"))
        expected = {home.key: {"home", "all"}, tour.key: {"tour", "all"}}
        self.assertEqual(monitoring_plan((prod,), (home, tour), subs, now), expected)
        self.assertEqual(monitoring_plan((prod,), (tour, home), subs, now), expected)
