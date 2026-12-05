"""Synthetic acceptance scenarios for independently editable subscription filters."""
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from theatre_radar.catalog import Credit, Performance, Production, Subscription, monitoring_plan
from theatre_radar.geometry import Layout, Position, build_graph
from theatre_radar.inventory import Observation, Seat, Snapshot
from theatre_radar.matching import TicketFilter, find_options


class SubscriptionScenarioTests(unittest.TestCase):
    def test_independent_price_changes_and_new_repertoire(self):
        now = datetime(2026, 12, 5, tzinfo=timezone.utc)
        productions = (
            Production("onegin", "vakhtangov", "onegin", "Onegin",
                       (Credit("tuminas", "director"),), "drama", "moscow"),
            Production("new", "other", "work", "New production",
                       (Credit("tuminas", "director"),), "drama", "moscow"),
        )
        first = Performance("mock", "1", "onegin", now + timedelta(days=1))
        second = Performance("mock", "2", "new", now + timedelta(days=2))
        broad = Subscription("broad", person_id="tuminas", role="director")
        specific = Subscription("specific", production_id="onegin")
        subs = (broad, specific)
        self.assertEqual(monitoring_plan(productions, (first,), subs, now),
                         {first.key: {"broad", "specific"}})
        self.assertEqual(monitoring_plan(productions, (first, second), subs, now),
                         {first.key: {"broad", "specific"}, second.key: {"broad"}})
        graph = build_graph(Layout((*first.key, "v1"),
                                   (Position("a", "stalls", "1", 0, 0, 0),
                                    Position("b", "stalls", "1", 1, 10, 0)),
                                   True, True, 10, (("a", "b"),)))
        observation = Observation(Snapshot(*first.key, now,
                                  (Seat("a", "free", 900000), Seat("b", "free", 900000)),
                                  True, True, True), "v1")
        default = TicketFilter(2, 800000, "confirmed")
        override = replace(default, max_price_kopecks=1500000)
        self.assertFalse(find_options(observation, first.key, default, now, graph=graph).groups)
        self.assertEqual(find_options(observation, first.key, override, now, graph=graph).groups,
                         (("a", "b"),))
        self.assertEqual(default.max_price_kopecks, 800000)
        paused = (broad, replace(specific, enabled=False))
        self.assertEqual(monitoring_plan(productions, (first, second), paused, now),
                         {first.key: {"broad"}, second.key: {"broad"}})
