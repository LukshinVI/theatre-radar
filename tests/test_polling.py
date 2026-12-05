import unittest
from datetime import datetime, timezone

from theatre_radar.inventory import Status
from theatre_radar.polling import Lease, Policy, PollingPolicy, retry_after_seconds


class PollingTests(unittest.TestCase):
    def make(self, **kwargs):
        policy = Policy(jitter=0, **kwargs)
        engine = PollingPolicy({"a": policy, "b": policy}, max_inflight=2)
        engine.reconcile({("a", "1"), ("a", "2"), ("b", "1")}, 0)
        return engine

    def test_source_concurrency_global_limit_and_spacing(self):
        e = self.make()
        a, b = e.acquire(0), e.acquire(0)
        self.assertEqual((a.key, b.key), (("a", "1"), ("b", "1")))
        self.assertIsNone(e.acquire(0))
        e.complete(a, Status.AVAILABLE, 1)
        self.assertIsNone(e.acquire(5))
        self.assertEqual(e.acquire(6).key, ("a", "2"))

    def test_rate_limit_is_source_wide_and_respects_retry_after(self):
        e = self.make()
        a = e.acquire(0)
        e.complete(a, Status.RATE_LIMITED, 1, retry_after=9000)
        b = e.acquire(1)
        self.assertEqual(b.key[0], "b")
        e.complete(b, Status.SOLD_OUT, 1)
        self.assertIsNone(e.acquire(2))
        self.assertEqual(e.sources["a"].next_at, 9001)
        e.reconcile({("a", "2")}, 2)
        self.assertIsNone(e.acquire(9000))
        self.assertEqual(e.acquire(9001).key, ("a", "2"))

    def test_blocked_requires_explicit_resume(self):
        e = self.make()
        a = e.acquire(0)
        e.complete(a, Status.BLOCKED, 0)
        e.reconcile({("a", "2")}, 0)
        self.assertIsNone(e.acquire(10000))
        e.resume("a", 10000)
        self.assertEqual(e.acquire(10000).key, ("a", "2"))

    def test_backoff_budget_and_resume_cannot_shorten_delay(self):
        e = self.make(interval=1, gap=1, backoff_base=2, backoff_cap=4, failure_budget=3)
        e.reconcile({("a", "1")}, 0)
        for now, expected in ((0, 2), (2, 6), (6, 10)):
            a = e.acquire(now)
            e.complete(a, Status.ERROR, now)
            self.assertEqual(e.sources["a"].next_at, expected)
        self.assertTrue(e.sources["a"].paused)
        e.resume("a", 7)
        self.assertIsNone(e.acquire(9))
        a = e.acquire(10)
        e.complete(a, Status.AVAILABLE, 10)
        self.assertEqual(e.sources["a"].failures, 0)

    def test_reconcile_removal_and_inflight_cancellation_not_assumed(self):
        e = self.make()
        a = e.acquire(0)
        e.reconcile({("a", "2")}, 1)
        self.assertIsNone(e.acquire(100))
        with self.assertRaises(ValueError):
            e.resume("a", 100)
        e.reconcile({("a", "1"), ("a", "2")}, 100)
        e.complete(a, Status.ERROR, 100)
        self.assertEqual(e.acquire(160).key, ("a", "2"))
        self.assertIn(("a", "1"), e.due)
        with self.assertRaises(ValueError):
            e.complete(a, Status.AVAILABLE, 160)

    def test_removed_completion_does_not_restore_key(self):
        e = self.make()
        a = e.acquire(0)
        e.reconcile(set(), 1)
        e.complete(a, Status.AVAILABLE, 1)
        self.assertEqual(e.due, {})

    def test_pending_unknown_and_success_reset(self):
        e = self.make(interval=1, gap=1, backoff_base=1, backoff_cap=8)
        e.reconcile({("a", "1")}, 0)
        for now, status in ((0, Status.PENDING), (1, Status.UNKNOWN), (3, Status.SOLD_OUT)):
            e.complete(e.acquire(now), status, now)
        self.assertEqual(e.sources["a"].failures, 0)

    def test_jitter_is_deterministic_and_nonnegative(self):
        p = Policy(jitter=20)
        keys = {("a", str(i)) for i in range(100)}
        a, b = PollingPolicy({"a": p}), PollingPolicy({"a": p})
        a.reconcile(keys, 5)
        b.reconcile(keys, 5)
        self.assertEqual(a.due, b.due)
        self.assertGreater(len(set(a.due.values())), 1)
        self.assertTrue(all(5 <= due <= 25 for due in a.due.values()))

    def test_invalid_inputs(self):
        for kwargs in ({"gap": 0}, {"jitter": -1}, {"backoff_cap": 1},
                       {"failure_budget": 33}, {"interval": True}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                Policy(**kwargs)
        with self.assertRaises(ValueError):
            PollingPolicy({}, max_inflight=0)
        with self.assertRaises(ValueError):
            PollingPolicy({"": Policy()})
        e = self.make()
        with self.assertRaises(ValueError):
            e.reconcile({("unknown", "1")}, 0)
        a = e.acquire(0)
        for lease, status, delay in ((Lease(999, a.key), Status.ERROR, None),
                                     (a, "ERROR", None), (a, Status.ERROR, -1)):
            with self.subTest(lease=lease, status=status), self.assertRaises(ValueError):
                e.complete(lease, status, 1, retry_after=delay)
        with self.assertRaises(ValueError):
            e.acquire(0)

    def test_retry_after_parser(self):
        now = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
        self.assertEqual(retry_after_seconds("120", now), 120)
        self.assertEqual(retry_after_seconds("Sat, 05 Dec 2026 12:02:00 GMT", now), 120)
        self.assertEqual(retry_after_seconds("Sat, 05 Dec 2026 11:00:00 GMT", now), 0)
        self.assertEqual(retry_after_seconds("9"*100, now), 10**12)
        for value in (None, "-5", "invalid", "Sat, 05 Dec 2026 12:02:00"):
            self.assertIsNone(retry_after_seconds(value, now))
        self.assertIsNone(retry_after_seconds("120", now.replace(tzinfo=None)))

    def test_mass_failure_isolation(self):
        policy = Policy(interval=300, gap=5, jitter=0, failure_budget=3)
        e = PollingPolicy({s: policy for s in ("healthy", "blocked", "limited", "broken")})
        e.reconcile({(s, str(i)) for s in e.sources for i in range(250)}, 0)
        counts = dict.fromkeys(e.sources, 0)
        statuses = {"healthy": Status.AVAILABLE, "blocked": Status.BLOCKED,
                    "limited": Status.RATE_LIMITED, "broken": Status.ERROR}
        for tick in range(1800):
            while (lease := e.acquire(tick)) is not None:
                source = lease.key[0]
                counts[source] += 1
                e.complete(lease, statuses[source], tick,
                           retry_after=600 if source == "limited" else None)
        self.assertEqual(counts, {"healthy": 360, "blocked": 1, "limited": 3, "broken": 3})
        self.assertFalse(e.sources["healthy"].paused)
        self.assertTrue(all(e.sources[s].paused for s in ("blocked", "limited", "broken")))
