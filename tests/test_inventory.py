import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from theatre_radar.inventory import Seat, Snapshot, State, Status, validate


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 5, tzinfo=timezone.utc)
        self.snapshot = Snapshot('mock', 'p', self.now, (Seat('a', 'free', 100),),
                                 True, True, True)

    def check(self, **changes):
        return validate(replace(self.snapshot, **changes), 'mock', 'p', self.now,
                        timedelta(minutes=5))

    def test_available(self):
        self.assertEqual(self.check().free, {'a'})

    def test_verified_empty(self):
        self.assertEqual(self.check(seats=()).status, Status.SOLD_OUT)

    def test_unverified_empty(self):
        for seats in ((), (Seat('a', 'locked'),), (Seat('a', 'sold'),)):
            with self.subTest(seats=seats):
                self.assertEqual(self.check(seats=seats, empty_means_sold_out=False).status,
                                 Status.UNKNOWN)

    def test_non_boolean_empty_flag(self):
        self.assertEqual(self.check(seats=(), empty_means_sold_out=1).status, Status.UNKNOWN)

    def test_verified_locked(self):
        self.assertEqual(self.check(seats=(Seat('a', 'locked'),)).status, Status.SOLD_OUT)

    def test_invalid_contracts(self):
        for changes in ({'complete': False}, {'locks_complete': False},
                        {'source': 'other'}, {'performance_id': 'other'},
                        {'observed_at': self.now - timedelta(minutes=6)},
                        {'observed_at': self.now + timedelta(seconds=1)},
                        {'observed_at': self.now.replace(tzinfo=None)},
                        {'seats': self.snapshot.seats * 2},
                        {'seats': (Seat(' ', 'free'),)},
                        {'seats': (Seat('a', 'invalid'),)},
                        {'seats': (Seat('a', 'free', True),)},
                        {'seats': (Seat('a', 'free', -1),)},
                        {'failure': Status.SOLD_OUT}, {'failure': 'BLOCKED'}):
            with self.subTest(changes=changes):
                self.assertEqual(self.check(**changes).status, Status.UNKNOWN)

    def test_unknown_price(self):
        self.assertEqual(self.check(seats=(Seat('a', 'free'),)).status, Status.AVAILABLE)

    def test_source_failures(self):
        for status in (Status.ERROR, Status.BLOCKED, Status.RATE_LIMITED, Status.PENDING):
            with self.subTest(status=status):
                self.assertEqual(self.check(failure=status).status, status)

    def test_state_recovery_and_reappearance(self):
        state = State('mock', 'p')

        def apply(seconds, **changes):
            stamp = self.now + timedelta(seconds=seconds)
            return state.apply(replace(self.snapshot, observed_at=stamp, **changes), stamp)

        self.assertEqual(apply(0), {'a'})
        self.assertEqual(apply(1, failure=Status.ERROR), set())
        self.assertEqual(state.health, Status.ERROR)
        self.assertEqual(state.last_good.free, {'a'})
        self.assertEqual(apply(2), set())
        self.assertEqual(apply(3, seats=()), set())
        self.assertEqual(apply(4), {'a'})

    def test_late_success_does_not_override_newer_failure(self):
        state = State('mock', 'p')
        state.apply(self.snapshot, self.now)
        stamp = self.now + timedelta(seconds=2)
        state.apply(replace(self.snapshot, observed_at=stamp, failure=Status.ERROR), stamp)
        state.apply(replace(self.snapshot, observed_at=self.now + timedelta(seconds=1),
                            seats=()), stamp)
        self.assertEqual(state.health, Status.ERROR)
        self.assertEqual(state.last_good.free, {'a'})

    def test_wrong_identity_cannot_mutate_state(self):
        state = State('mock', 'p')
        state.apply(replace(self.snapshot, source='other'), self.now)
        self.assertIsNone(state.last_observed_at)
        self.assertIsNone(state.last_good)

    def test_unverified_empty_does_not_erase_inventory(self):
        state = State('mock', 'p')
        state.apply(self.snapshot, self.now)
        stamp = self.now + timedelta(seconds=1)
        state.apply(replace(self.snapshot, observed_at=stamp, seats=(),
                            empty_means_sold_out=False), stamp)
        self.assertEqual(state.health, Status.UNKNOWN)
        self.assertEqual(state.last_good.free, {'a'})

    def test_expired_or_unhealthy_inventory_not_current(self):
        state = State('mock', 'p')
        state.apply(self.snapshot, self.now)
        self.assertEqual(state.current(self.now).status, Status.AVAILABLE)
        self.assertEqual(state.current(self.now + timedelta(minutes=6)).status, Status.UNKNOWN)
        stamp = self.now + timedelta(seconds=1)
        state.apply(replace(self.snapshot, observed_at=stamp, failure=Status.ERROR), stamp)
        self.assertEqual(state.current(stamp).status, Status.ERROR)
        self.assertEqual(state.current(stamp).free, frozenset())
        self.assertEqual(state.last_good.free, {'a'})

    def test_malformed_normalized_input(self):
        for changes in ({'observed_at': None}, {'seats': None}, {'seats': (None,)}):
            with self.subTest(changes=changes):
                self.assertEqual(self.check(**changes).status, Status.UNKNOWN)

    def test_dst_fold_uses_absolute_time(self):
        from zoneinfo import ZoneInfo
        tz = ZoneInfo('Europe/Amsterdam')
        before = datetime(2026, 10, 25, 2, 30, tzinfo=tz, fold=0)
        after = before.replace(fold=1)
        result = validate(replace(self.snapshot, observed_at=before), 'mock', 'p',
                          after, timedelta(minutes=5))
        self.assertEqual(result.status, Status.UNKNOWN)
        state = State('mock', 'p')
        state.apply(replace(self.snapshot, observed_at=before), before)
        state.apply(replace(self.snapshot, observed_at=after, seats=()), after)
        self.assertEqual(state.health, Status.SOLD_OUT)
