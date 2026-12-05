import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from theatre_radar.catalog import Performance, Production, Subscription
from theatre_radar.delivery import (Outcome, begin, claim, finish, recover, resolve)
from theatre_radar.event_state import apply_observation, pending
from theatre_radar.inventory import Observation, Seat, Snapshot, Status
from theatre_radar.matching import TicketFilter
from theatre_radar.storage import Store


class DeliveryTests(unittest.TestCase):
    now = datetime(2026, 12, 5, tzinfo=timezone.utc)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"delivery.db"
        self.store = Store(self.path)
        self.addCleanup(lambda: self.store.close())
        self.prod = Production("p","theatre","work","Test performance")
        self.show = Performance("mock","1","p",self.now+timedelta(days=1))
        self.sub = Subscription("s", production_id="p")
        self.store.create("a",self.sub,TicketFilter(1,800000),now=self.now)
        self.observe()

    def t(self, seconds=0):
        return self.now+timedelta(seconds=seconds)

    def observe(self, seconds=0, price=700000, free=True, failure=None, show=None):
        show = show or self.show
        obs = Observation(Snapshot(*show.key,self.t(seconds),
                                    (Seat("a","free" if free else "sold",price),),
                                    True,True,True,failure),"v1")
        self.assertTrue(apply_observation(self.store,self.prod,show,obs,self.t(seconds)))

    def restart(self):
        self.store.close()
        self.store = Store(self.path)

    def phase(self):
        row = self.store.db.execute("SELECT phase,attempts FROM delivery WHERE owner='a' AND performance='1'").fetchone()
        return row

    def start(self, seconds=0):
        lease = claim(self.store,"a",self.t(seconds))
        self.assertIsNotNone(lease)
        self.assertIsNotNone(begin(self.store,lease,self.t(seconds)))
        return lease

    def test_success_and_overlap_refresh_dedup(self):
        lease = claim(self.store,"a",self.now)
        self.assertIsNone(claim(self.store,"a",self.now))
        self.assertIsNone(claim(self.store,"b",self.now))
        self.assertIsNotNone(begin(self.store,lease,self.now))
        self.assertIsNone(begin(self.store,lease,self.now))
        self.observe(1)
        self.assertTrue(finish(self.store,lease,Outcome.DELIVERED,self.t(1)))
        self.assertFalse(finish(self.store,lease,Outcome.DELIVERED,self.t(1)))
        self.assertEqual(pending(self.store,self.t(1)),())
        self.assertIsNone(claim(self.store,"a",self.t(1)))
        self.observe(2,free=False)
        self.observe(3)
        self.assertIsNotNone(claim(self.store,"a",self.t(3)))

    def test_claim_expiry_and_stale_before_begin(self):
        old = claim(self.store,"a",self.now)
        self.restart()
        self.assertIsNone(claim(self.store,"a",self.t(29)))
        new = claim(self.store,"a",self.t(30))
        self.assertNotEqual(old.token,new.token)
        self.assertIsNone(begin(self.store,old,self.t(30)))
        self.observe(31,price=750000)
        self.assertIsNone(begin(self.store,new,self.t(31)))
        fresh = claim(self.store,"a",self.t(31))
        self.assertEqual(begin(self.store,fresh,self.t(31)).payload["option"]["prices_kopecks"],[750000])

    def test_pause_or_failure_before_send(self):
        lease = claim(self.store,"a",self.now)
        self.store.edit("a",1,replace(self.sub,enabled=False),TicketFilter(),now=self.t(1))
        self.assertIsNone(begin(self.store,lease,self.t(1)))
        self.assertIsNone(claim(self.store,"a",self.t(1)))
        self.store.edit("a",2,self.sub,TicketFilter(),now=self.t(2))
        lease = claim(self.store,"a",self.t(2))
        self.observe(3,failure=Status.ERROR)
        self.assertIsNone(begin(self.store,lease,self.t(3)))
        self.assertIsNone(claim(self.store,"a",self.t(3)))
        self.observe(4)
        self.assertIsNotNone(claim(self.store,"a",self.t(4)))

    def test_safe_retry_and_recipient_wide_rate_limit(self):
        lease = self.start()
        self.assertTrue(finish(self.store,lease,Outcome.RATE_LIMITED,self.now,retry_after=60))
        self.observe(1,show=replace(self.show,id="2"))
        self.restart()
        self.assertIsNone(claim(self.store,"a",self.t(59)))
        next_lease = self.start(60)
        self.assertEqual(next_lease.performance,"1")
        self.assertTrue(finish(self.store,next_lease,Outcome.RETRY,self.t(60)))
        other = self.start(61)
        self.assertEqual(other.performance,"2")
        self.assertTrue(finish(self.store,other,Outcome.DELIVERED,self.t(61)))
        self.assertIsNone(claim(self.store,"a",self.t(69)))
        self.assertIsNotNone(claim(self.store,"a",self.t(70)))

    def test_uncertain_timeout_and_crash_survive_reopen(self):
        lease = self.start()
        self.restart()
        recover(self.store,"a",self.t(30))
        self.assertEqual(self.phase(),("uncertain",1))
        self.assertFalse(finish(self.store,lease,Outcome.RETRY,self.t(30)))
        self.observe(31,price=750000)
        self.assertIsNone(claim(self.store,"a",self.t(31)))
        self.assertFalse(resolve(self.store,"b","mock","1",delivered=False))
        self.assertTrue(resolve(self.store,"a","mock","1",delivered=True))
        # A confirmed older message must not acknowledge a changed option.
        fresh = self.start(31)
        self.assertTrue(finish(self.store,fresh,Outcome.UNCERTAIN,self.t(31)))
        self.observe(32,price=750000)
        self.assertIsNone(claim(self.store,"a",self.t(32)))
        self.assertTrue(resolve(self.store,"a","mock","1",delivered=True))
        self.assertEqual(pending(self.store,self.t(32)),())

    def test_retry_budget_and_permanent_rejection(self):
        for sec in (0,5,15,35,75):
            lease = self.start(sec)
            self.assertTrue(finish(self.store,lease,Outcome.RETRY,self.t(sec)))
        self.assertEqual(self.phase(),("held",5))
        self.assertIsNone(claim(self.store,"a",self.t(200)))
        self.assertTrue(resolve(self.store,"a","mock","1",delivered=False))
        lease = self.start(200)
        self.assertTrue(finish(self.store,lease,Outcome.REJECTED,self.t(200)))
        self.assertEqual(self.phase(),("held",1))
        self.assertIsNone(claim(self.store,"a",self.t(201)))

    def test_rate_limit_over_bound_is_not_shortened(self):
        lease = self.start()
        self.assertTrue(finish(self.store,lease,Outcome.RATE_LIMITED,self.now,retry_after=10**12))
        self.assertEqual(self.phase(),("held",1))
        self.assertTrue(resolve(self.store,"a","mock","1",delivered=False))
        self.observe(100)
        self.assertIsNone(claim(self.store,"a",self.t(100)))
        self.assertIsNone(claim(self.store,"a",self.t(86401)))

    def test_expired_inventory_and_validation(self):
        lease = claim(self.store,"a",self.t(295))
        self.assertIsNone(begin(self.store,lease,self.t(301)))
        self.assertIsNone(claim(self.store,"a",self.t(301)))
        with self.assertRaises(ValueError):
            claim(self.store,"a",self.now.replace(tzinfo=None))
        with self.assertRaises(ValueError):
            claim(self.store,"",self.now)
        self.observe(302)
        lease = self.start(302)
        for outcome,delay in (("bad",None),(Outcome.RETRY,1),(Outcome.RATE_LIMITED,-1),
                              (Outcome.RATE_LIMITED,True)):
            with self.assertRaises(ValueError):
                finish(self.store,lease,outcome,self.t(302),retry_after=delay)
        with self.assertRaises(ValueError):
            resolve(self.store,"a","mock","1",delivered=None)
        self.assertFalse(resolve(self.store,"a","mock","1",delivered=False))
        self.assertTrue(finish(self.store,lease,Outcome.DELIVERED,self.t(303)))

    def test_delivery_success_during_source_failure(self):
        lease = self.start()
        self.observe(1,failure=Status.ERROR)
        self.assertTrue(finish(self.store,lease,Outcome.DELIVERED,self.t(1)))
        self.observe(2)
        self.assertEqual(pending(self.store,self.t(2)),())
