import sqlite3
from contextlib import closing
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from theatre_radar.catalog import Credit, Performance, Production, Subscription
from theatre_radar.event_state import (acknowledge, apply_observation, current_status, pending)
from theatre_radar.geometry import Layout, Position, build_graph
from theatre_radar.inventory import Observation, Seat, Snapshot, Status
from theatre_radar.matching import TicketFilter
from theatre_radar.storage import SCHEMA, SCHEMA_VERSION, Store


class EventTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "state.db"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.now = datetime(2026, 12, 5, tzinfo=timezone.utc)
        self.prod = Production("p", "theatre", "work", "Play", (Credit("director", "director"),),
                               "drama", "city")
        self.show = Performance("mock", "1", "p", self.now+timedelta(days=1))
        self.sub = Subscription("broad", person_id="director", role="director")
        self.spec = Subscription("specific", production_id="p")
        self.graph = build_graph(Layout((*self.show.key, "v1"),
                          (Position("a", "stalls", "1", 1, 0, 0),
                           Position("b", "stalls", "1", 2, 1, 0)),
                          True, True, 1, (("a", "b"),)))
        self.filter = TicketFilter(2, 800000, "confirmed", frozenset({"stalls"}))

    def stamp(self, offset):
        return self.now+timedelta(seconds=offset)

    def observation(self, offset=0, price=700000, free=True, failure=None):
        seats = (Seat("a", "free" if free else "locked", price),
                 Seat("b", "free" if free else "sold", price))
        return Observation(Snapshot(*self.show.key, self.stamp(offset), seats,
                                    True, True, True, failure), "v1")

    def apply(self, offset=0, **kwargs):
        return apply_observation(self.store, self.prod, self.show, self.observation(offset, **kwargs),
                                 self.stamp(offset), graph=self.graph)

    def subscribe(self, owner="a", selector=None, filt=None):
        return self.store.create(owner, selector or self.sub, filt or self.filter, now=self.now)

    def test_owner_dedup_ack_and_return(self):
        self.subscribe()
        self.subscribe(selector=self.spec)
        self.subscribe("b", filt=replace(self.filter, max_price_kopecks=100000))
        self.assertTrue(self.apply())
        notices = pending(self.store, self.now)
        self.assertEqual(len(notices), 1)
        notice = notices[0]
        self.assertEqual(notice.owner, "a")
        self.assertEqual(notice.payload["option"]["seats"], ["a", "b"])
        self.assertEqual(notice.payload["option"]["subscriptions"], [["broad", 1], ["specific", 1]])
        self.assertEqual(notice.payload["option"]["adjacency"], "confirmed")
        self.assertTrue(acknowledge(self.store, notice, self.now))
        self.assertFalse(acknowledge(self.store, notice, self.now))
        self.assertTrue(self.apply(1))
        self.assertFalse(pending(self.store, self.stamp(1)))
        self.assertTrue(self.apply(2, free=False))
        self.assertEqual(current_status(self.store, self.show.key, self.stamp(2)), Status.SOLD_OUT)
        self.assertTrue(self.apply(3))
        self.assertEqual(len(pending(self.store, self.stamp(3))), 1)

    def test_price_change_and_edit_without_new_snapshot(self):
        self.subscribe()
        self.apply(price=900000)
        self.assertFalse(pending(self.store, self.now))
        changed = self.store.edit("a", 1, self.sub, replace(self.filter, max_price_kopecks=1500000),
                                  now=self.stamp(1))
        notice = pending(self.store, self.stamp(1))[0]
        self.assertEqual(notice.payload["option"]["subscriptions"], [["broad", changed.revision]])
        self.assertTrue(acknowledge(self.store, notice, self.stamp(1)))
        self.apply(2, price=850000)
        self.assertEqual(pending(self.store, self.stamp(2))[0].payload["option"]["prices_kopecks"],
                         [850000, 850000])
        self.store.edit("a", 2, self.sub, self.filter, now=self.stamp(3))
        self.assertFalse(pending(self.store, self.stamp(3)))
        self.apply(4, price=750000)
        self.assertEqual(len(pending(self.store, self.stamp(4))), 1)

    def test_pause_resume_and_stale_ack(self):
        self.subscribe()
        self.apply()
        old = pending(self.store, self.now)[0]
        self.store.edit("a", 1, replace(self.sub, enabled=False), self.filter, now=self.stamp(1))
        self.assertFalse(pending(self.store, self.stamp(1)))
        self.store.edit("a", 2, self.sub, self.filter, now=self.stamp(2))
        current = pending(self.store, self.stamp(2))[0]
        self.assertGreater(current.revision, old.revision)
        self.assertFalse(acknowledge(self.store, old, self.stamp(2)))
        self.store.delete("a", "broad", 3, now=self.stamp(3))
        self.assertFalse(pending(self.store, self.stamp(3)))

    def test_failure_suspends_and_restart_preserves(self):
        self.subscribe()
        self.apply()
        old = pending(self.store, self.now)[0]
        self.apply(1, failure=Status.RATE_LIMITED)
        self.assertFalse(pending(self.store, self.stamp(1)))
        self.assertEqual(current_status(self.store, self.show.key, self.stamp(1)), Status.RATE_LIMITED)
        row = self.store.db.execute("SELECT current_json,last_good_json FROM events").fetchone()
        self.assertIsNone(row[0])
        self.assertIsNotNone(row[1])
        reopened = Store(self.path)
        self.addCleanup(reopened.close)
        self.assertFalse(pending(reopened, self.stamp(1)))
        self.assertTrue(apply_observation(reopened, self.prod, self.show, self.observation(2),
                                          self.stamp(2), graph=self.graph))
        recovered = pending(reopened, self.stamp(2))[0]
        self.assertGreater(recovered.revision, old.revision)
        self.assertFalse(acknowledge(reopened, old, self.stamp(2)))
        self.assertTrue(acknowledge(reopened, recovered, self.stamp(2)))
        self.apply(3, failure=Status.ERROR)
        self.apply(4)
        self.assertFalse(pending(self.store, self.stamp(4)))

    def test_expired_wrong_identity_and_order(self):
        self.subscribe()
        self.apply()
        old = pending(self.store, self.now)[0]
        self.assertFalse(self.apply())
        other = replace(self.observation(1), snapshot=replace(self.observation(1).snapshot,
                                                              source="other"))
        self.assertFalse(apply_observation(self.store, self.prod, self.show, other, self.stamp(1)))
        self.assertFalse(pending(self.store, self.stamp(301)))
        self.assertFalse(acknowledge(self.store, old, self.stamp(301)))
        self.assertEqual(current_status(self.store, self.show.key, self.stamp(301)), Status.UNKNOWN)
        self.assertEqual(current_status(self.store, ("missing", "1"), self.now), Status.UNKNOWN)
        self.assertFalse(apply_observation(self.store, self.prod, self.show, self.observation(1),
                                           self.now))
        self.store.edit("a", 1, self.sub, self.filter, now=self.stamp(301))
        self.assertFalse(pending(self.store, self.stamp(301)))
        self.apply(302)
        self.assertEqual(len(pending(self.store, self.stamp(302))), 1)
        with self.assertRaises(ValueError):
            apply_observation(self.store, replace(self.prod, id="other"), self.show,
                              self.observation(303), self.stamp(303))

    def test_edit_after_failure_and_owner_isolation(self):
        self.subscribe()
        self.subscribe("b")
        self.apply()
        self.apply(1, failure=Status.BLOCKED)
        self.store.edit("a", 1, self.sub, replace(self.filter, max_price_kopecks=1), now=self.stamp(2))
        self.assertFalse(pending(self.store, self.stamp(2)))
        self.apply(3)
        self.assertEqual([x.owner for x in pending(self.store, self.stamp(3))], ["b"])

    def test_atomic_rollback_on_reconciliation_failure(self):
        self.subscribe()
        with patch("theatre_radar.event_state.find_options", side_effect=RuntimeError("test")):
            with self.assertRaises(RuntimeError):
                self.apply()
        self.assertEqual(current_status(self.store, self.show.key, self.now), Status.UNKNOWN)
        self.assertFalse(pending(self.store, self.now))
        self.apply()
        previous = pending(self.store, self.now)
        with patch("theatre_radar.event_state.find_options", side_effect=RuntimeError("test")):
            with self.assertRaises(RuntimeError):
                self.store.edit("a", 1, self.sub, self.filter, now=self.stamp(1))
        self.assertEqual(self.store.list("a")[0].revision, 1)
        self.assertEqual(pending(self.store, self.now), previous)

    def test_migrate_v1(self):
        old = Path(self.tmp.name) / "v1.db"
        with closing(sqlite3.connect(old)) as db, db:
            for sql in SCHEMA:
                db.execute(sql)
            db.execute("PRAGMA user_version=1")
            self.subscribe()
            spec = self.store.db.execute("SELECT spec FROM subscriptions").fetchone()[0]
            db.execute("INSERT INTO subscriptions VALUES ('a','broad',1,0,?)", (spec,))
        migrated = Store(old)
        self.addCleanup(migrated.close)
        self.assertEqual(migrated.db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
        self.assertEqual(migrated.list("a")[0].selector, self.sub)
        self.assertTrue(apply_observation(migrated, self.prod, self.show, self.observation(),
                                          self.now, graph=self.graph))
        self.assertEqual(len(pending(migrated, self.now)), 1)
