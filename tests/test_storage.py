import sqlite3
from contextlib import closing
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from theatre_radar.catalog import Subscription
from theatre_radar.matching import TicketFilter
from theatre_radar.storage import Conflict, Store


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "state.db"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.sub = Subscription("s", person_id="director", role="director",
                                weekdays=frozenset({1, 5}),
                                from_at=datetime(2026, 12, 5, tzinfo=timezone.utc))
        self.filter = TicketFilter(2, 800000, "inferred", frozenset({"stalls"}))

    def test_owner_scope_and_restart(self):
        self.assertEqual(self.store.create("a", self.sub, self.filter).revision, 1)
        other = self.store.create("b", self.sub, replace(self.filter, max_price_kopecks=1500000))
        second = Store(self.path)
        self.addCleanup(second.close)
        self.assertEqual(second.list("a")[0].selector, self.sub)
        self.assertEqual(second.list("a")[0].tickets, self.filter)
        self.assertEqual(second.list("b"), (other,))
        self.assertEqual(second.list("c"), ())
        self.assertEqual(second.db.execute("PRAGMA journal_mode").fetchone()[0], "wal")

    def test_independent_filters_and_optimistic_edits(self):
        self.store.create("a", self.sub, self.filter)
        specific = replace(self.sub, id="specific", production_id="one")
        self.store.create("a", specific, replace(self.filter, max_price_kopecks=1500000))
        paused = self.store.edit("a", 1, replace(self.sub, enabled=False), self.filter)
        self.assertEqual(paused.revision, 2)
        self.assertFalse(paused.selector.enabled)
        self.assertTrue(self.store.list("a")[1].selector.enabled)
        self.assertEqual(self.store.list("a")[1].tickets.max_price_kopecks, 1500000)
        for owner, version in (("b", 2), ("a", 1)):
            with self.assertRaises(Conflict):
                self.store.edit(owner, version, self.sub, self.filter)
        self.assertEqual(self.store.edit("a", 2, self.sub, self.filter).revision, 3)

    def test_delete_tombstone_and_conflicts(self):
        self.store.create("a", self.sub, self.filter)
        with self.assertRaises(Conflict):
            self.store.create("a", self.sub, self.filter)
        with self.assertRaises(Conflict):
            self.store.delete("b", "s", 1)
        self.store.delete("a", "s", 1)
        self.assertEqual(self.store.list("a"), ())
        with self.assertRaises(Conflict):
            self.store.create("a", self.sub, self.filter)
        with self.assertRaises(Conflict):
            self.store.edit("a", 2, self.sub, self.filter)
        with self.assertRaises(Conflict):
            self.store.delete("a", "s", 2)

    def test_invalid_inputs(self):
        for owner in ("", "x"*129, "a\n", 1):
            with self.assertRaises(ValueError):
                self.store.list(owner)
        for revision in (True, 0, -1):
            with self.assertRaises(ValueError):
                self.store.delete("a", "s", revision)
        for selector, filt in (
            (replace(self.sub, enabled=1), self.filter),
            (replace(self.sub, role="x"*129), self.filter),
            (self.sub, replace(self.filter, sectors={"stalls"})),
            (self.sub, replace(self.filter, sectors=frozenset({""}))),
            (self.sub, TicketFilter(101)),
            (self.sub, replace(self.filter, max_price_kopecks=2**53)),
            (None, self.filter),
        ):
            with self.assertRaises(ValueError):
                self.store.create("a", selector, filt)
        self.assertEqual(self.store.list("a"), ())

    def test_limits_and_rollback(self):
        for i in range(100):
            self.store.create("a", replace(self.sub, id=str(i)), self.filter)
        with self.assertRaises(Conflict):
            self.store.create("a", self.sub, self.filter)
        self.store.delete("a", "0", 1)
        self.store.create("a", self.sub, self.filter)
        self.assertEqual(len(self.store.list("a")), 100)
        with self.assertRaises(RuntimeError):
            with self.store.transaction():
                self.store.db.execute("DELETE FROM subscriptions")
                raise RuntimeError("abort")
        self.assertEqual(len(self.store.list("a")), 100)

    def test_unsupported_version(self):
        other = Path(self.tmp.name) / "other.db"
        with closing(sqlite3.connect(other)) as conn, conn:
            conn.execute("PRAGMA user_version=999")
        with self.assertRaises(RuntimeError):
            Store(other)

    def test_v2_migration_preserves_subscriptions_and_catalog(self):
        from datetime import timedelta
        from theatre_radar.catalog_storage import CatalogEvent, CatalogSnapshot, current, publish
        from theatre_radar.storage import EVENT_SCHEMA, SCHEMA, SCHEMA_VERSION

        old = Path(self.tmp.name) / "v2.db"
        self.store.create("a", self.sub, self.filter)
        spec = self.store.db.execute("SELECT spec FROM subscriptions").fetchone()[0]
        with closing(sqlite3.connect(old)) as conn, conn:
            for sql in (*SCHEMA, *EVENT_SCHEMA):
                conn.execute(sql)
            conn.execute("PRAGMA user_version=2")
            conn.execute("INSERT INTO subscriptions VALUES ('a','s',1,0,?)", (spec,))
        migrated = Store(old)
        self.addCleanup(migrated.close)
        self.assertEqual(migrated.db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
        self.assertEqual(migrated.list("a")[0].selector, self.sub)
        now = datetime(2026, 12, 5, tzinfo=timezone.utc)
        event = CatalogEvent("101", now + timedelta(days=1), "City", "Stage")
        snap = CatalogSnapshot("mock", "production", "Test", now, (event,), True)
        self.assertTrue(publish(migrated, snap, now))
        self.assertEqual(current(migrated, "mock", "production", now), snap)
