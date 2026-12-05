from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import sqlite3
import tempfile
import unittest
from pathlib import Path

from theatre_radar.catalog_storage import (CATALOG_SCHEMA, CatalogEvent, CatalogSnapshot,
                                           current, last_good, mark_failed, publish)


class LocalStore:
    """Exercise the real SQLite statements using the Store transaction contract."""
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.execute("PRAGMA foreign_keys=ON")

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def close(self):
        self.db.close()


class CatalogStorageTests(unittest.TestCase):
    now = datetime(2026, 12, 5, tzinfo=timezone.utc)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "catalog.db"
        self.store = LocalStore(self.path)
        self.addCleanup(self.store.close)
        with self.store.transaction():
            for sql in CATALOG_SCHEMA:
                self.store.db.execute(sql)
        home = self.now.astimezone(timezone(timedelta(hours=3))) + timedelta(days=1)
        tour = home.astimezone(timezone(timedelta(hours=5))) + timedelta(days=2)
        self.one = CatalogEvent("101", home, "Moscow", "Main stage",
                                "https://www.maly.ru/buy-tickets#/event/101")
        self.two = CatalogEvent("102", tour, "Tour city", "Tour stage")
        self.snapshot = CatalogSnapshot("maly-ubs", "production", "Test production", self.now,
                                        (self.one, self.two), True)
        self.key = (self.snapshot.source, self.snapshot.production)

    def stamp(self, seconds):
        return self.now + timedelta(seconds=seconds)

    def test_roundtrip_reopen_and_timezone(self):
        self.assertIsNone(current(self.store, *self.key, self.now))
        self.assertIsNone(last_good(self.store, *self.key))
        self.assertTrue(publish(self.store, self.snapshot, self.now))
        second = LocalStore(self.path)
        self.addCleanup(second.close)
        restored = current(second, *self.key, self.now)
        self.assertEqual(restored, self.snapshot)
        self.assertEqual(restored.events[1].starts_at.utcoffset(), timedelta(hours=5))
        self.assertEqual(restored.events[1].city, "Tour city")
        self.assertEqual(last_good(second, *self.key), self.snapshot)

    def test_fail_closed_stale_and_recovery(self):
        publish(self.store, self.snapshot, self.now)
        self.assertFalse(publish(self.store, self.snapshot, self.now))
        self.assertFalse(mark_failed(self.store, *self.key, self.now, self.now))
        self.assertTrue(mark_failed(self.store, *self.key, self.stamp(1), self.stamp(1)))
        self.assertIsNone(current(self.store, *self.key, self.stamp(1)))
        self.assertEqual(last_good(self.store, *self.key), self.snapshot)
        self.assertFalse(publish(self.store, self.snapshot, self.stamp(1)))
        newer = replace(self.snapshot, observed_at=self.stamp(2))
        self.assertTrue(publish(self.store, newer, self.stamp(2)))
        self.assertEqual(current(self.store, *self.key, self.stamp(2)), newer)
        self.assertIsNone(current(self.store, *self.key, self.stamp(86403)))
        self.assertIsNone(current(self.store, *self.key, self.now))
        self.assertFalse(mark_failed(self.store, *self.key, self.stamp(3), self.stamp(86404)))
        self.assertTrue(mark_failed(self.store, "other", "missing", self.now, self.now))
        self.assertIsNone(last_good(self.store, "other", "missing"))

    def test_invalid_partial_and_mismatched_metadata(self):
        publish(self.store, self.snapshot, self.now)
        for change in (dict(complete=False), dict(events=()), dict(events=(self.one,self.one)),
                       dict(events=(replace(self.one, city=""),)),
                       dict(events=(replace(self.one, starts_at=self.now.replace(tzinfo=None)),)),
                       dict(events=(replace(self.one, purchase_url="https://other.invalid/101"),)),
                       dict(events=(replace(self.one, purchase_url=self.one.purchase_url+"2"),)),
                       dict(events=(replace(self.one, venue=" "),)),
                       dict(events=(None,)), dict(events=[self.one]), dict(source="")):
            with self.assertRaises(ValueError):
                publish(self.store, replace(self.snapshot, observed_at=self.stamp(1), **change),
                        self.stamp(1))
        self.assertEqual(current(self.store, *self.key, self.stamp(1)), self.snapshot)
        with self.assertRaises(ValueError):
            publish(self.store, None, self.now)
        self.assertFalse(publish(self.store, replace(self.snapshot, observed_at=self.stamp(1)), self.now))
        with self.assertRaises(ValueError):
            current(self.store, *self.key, self.now, max_age=timedelta(seconds=-1))

    def test_scope_replacement_and_atomic_collision(self):
        publish(self.store, self.snapshot, self.now)
        other = replace(self.snapshot, production="other", events=(self.one,))
        with self.assertRaises(ValueError):
            publish(self.store, other, self.now)
        self.assertIsNone(current(self.store, "maly-ubs", "other", self.now))
        self.assertEqual(current(self.store, *self.key, self.now), self.snapshot)
        newer = replace(self.snapshot, observed_at=self.stamp(1), events=(self.two,))
        self.assertTrue(publish(self.store, newer, self.stamp(1)))
        self.assertEqual(current(self.store, *self.key, self.stamp(1)), newer)
        with self.assertRaises(ValueError):
            publish(self.store, other, self.stamp(1))
        independent = replace(other, events=(replace(self.two, id="103"),))
        self.assertTrue(publish(self.store, independent, self.stamp(1)))
        self.assertEqual(current(self.store, "maly-ubs", "other", self.stamp(1)), independent)
