import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from theatre_radar.catalog import (Credit, Performance, Person, Production, Subscription,
                                   monitoring_plan, normalize, resolve_person)


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 5, tzinfo=timezone.utc)
        self.p = Production("p1", "t1", "w1", "One", (Credit("d1", "director"),),
                            "drama", "moscow")
        self.other = replace(self.p, id="p2", theatre_id="t2",
                             credits=(Credit("d1", "actor"),))
        self.show = Performance("mock", "s1", "p1", self.now + timedelta(days=1))
        self.show2 = replace(self.show, id="s2", production_id="p2")

    def test_normalization_and_explicit_alias(self):
        self.assertEqual(normalize('  «ЁЛКА»  '), "елка")
        people = (Person("d1", ("Rimas Tuminas", "Римас Туминас")),)
        self.assertEqual(resolve_person(" римас  туминас ", people), "d1")
        self.assertIsNone(resolve_person("Tuminas", people))

    def test_ambiguous_names_not_merged(self):
        people = (Person("1", ("A",)), Person("2", ("a",)))
        self.assertIsNone(resolve_person("A", people))

    def test_role_and_work_are_distinct(self):
        director = Subscription("d", person_id="d1", role="director")
        work = Subscription("w", work_id="w1")
        plan = monitoring_plan((self.p, self.other), (self.show, self.show2),
                               (director, work), self.now)
        self.assertEqual(plan, {self.show.key: {"d", "w"}, self.show2.key: {"w"}})

    def test_combined_filters(self):
        sub = Subscription("s", theatre_id="t1", person_id="d1", role="director",
                           genre="drama", city="moscow", weekdays=frozenset({6}),
                           from_at=self.show.starts_at, until_at=self.show.starts_at+timedelta(days=1))
        self.assertTrue(sub.matches(self.p, self.show, self.now))
        for changed in (replace(sub, city="other"), replace(sub, enabled=False),
                        replace(sub, weekdays=frozenset({0})),
                        replace(sub, from_at=None, until_at=self.show.starts_at)):
            self.assertFalse(changed.matches(self.p, self.show, self.now))

    def test_duplicate_check_is_shared_but_sources_stay_separate(self):
        other_source = replace(self.show, source="other")
        subs = (Subscription("a", production_id="p1"), Subscription("b", theatre_id="t1"))
        plan = monitoring_plan((self.p,), (self.show, self.show, other_source), subs, self.now)
        self.assertEqual(len(plan), 2)
        self.assertTrue(all(v == {"a", "b"} for v in plan.values()))

    def test_past_unknown_and_naive_are_not_scheduled(self):
        shows = (replace(self.show, starts_at=self.now), replace(self.show, id="s2",
                 production_id="unknown"), replace(self.show, id="s3", starts_at=self.now.replace(tzinfo=None)))
        self.assertEqual(monitoring_plan((self.p,), shows,
                         (Subscription("s", theatre_id="t1"),), self.now), {})

    def test_conflicting_keys_rejected(self):
        with self.assertRaises(ValueError):
            monitoring_plan((self.p,), (self.show, replace(self.show, production_id="p2")), (), self.now)
        with self.assertRaises(ValueError):
            monitoring_plan((self.p, replace(self.p, title="Other")), (), (), self.now)
        with self.assertRaises(ValueError):
            monitoring_plan((self.p,), (), (Subscription("s", theatre_id="t1"),
                            Subscription("s", theatre_id="t2")), self.now)

    def test_invalid_subscription(self):
        for kwargs in ({}, {"role": "director", "theatre_id": "t1"},
                       {"theatre_id": "t1", "weekdays": frozenset({7})},
                       {"theatre_id": "t1", "from_at": self.now.replace(tzinfo=None)}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                Subscription("s", **kwargs)

    def test_index_matches_reference_across_all_selectors(self):
        subs = (
            Subscription("p", production_id="p1"),
            Subscription("t", theatre_id="t2"),
            Subscription("w", work_id="w1"),
            Subscription("person", person_id="d1"),
            Subscription("director", person_id="d1", role="director"),
            Subscription("actor", person_id="d1", role="actor"),
            Subscription("genre", genre="drama"),
            Subscription("city", city="moscow"),
            Subscription("combined", work_id="w1", theatre_id="t2"),
            Subscription("disabled", theatre_id="t1", enabled=False),
            Subscription("date", theatre_id="t1", until_at=self.show.starts_at),
        )
        productions = (replace(self.p, credits=self.p.credits * 2), self.other)
        shows = (self.show, self.show2, replace(self.show, id="s3"))
        by_id = {p.id: p for p in productions}
        expected = {p.key: frozenset(s.id for s in subs
                    if s.matches(by_id[p.production_id], p, self.now)) for p in shows}
        self.assertEqual(monitoring_plan(productions, shows, subs, self.now), expected)

    def test_invalid_selector_and_weekday_types(self):
        for args in ({"theatre_id": " "}, {"theatre_id": "t1", "production_id": ""},
                     {"theatre_id": "t1", "weekdays": frozenset({True})}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                Subscription("s", **args)

    def test_dst_fold_is_future_and_conflicting_duplicate(self):
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("Europe/Amsterdam")
        before = datetime(2026, 10, 25, 2, 30, tzinfo=tz, fold=0)
        after = before.replace(fold=1)
        sub = Subscription("s", theatre_id="t1", from_at=before, until_at=after)
        self.assertFalse(sub.matches(self.p, replace(self.show, starts_at=after), before))
        sub = Subscription("s", theatre_id="t1")
        self.assertTrue(sub.matches(self.p, replace(self.show, starts_at=after), before))
        with self.assertRaises(ValueError):
            monitoring_plan((self.p,), (replace(self.show, starts_at=before),
                            replace(self.show, starts_at=after)), (sub,), before)

    def test_seeded_index_equivalence(self):
        import random
        rng = random.Random(261205)
        productions = tuple(Production(f"p{i}", f"t{i%4}", f"w{i%7}", str(i),
                           (Credit(f"d{i%5}", "director"),),
                           f"g{i%2}", "moscow") for i in range(40))
        shows = tuple(Performance("mock", str(i), p.id, self.now + timedelta(days=i%8+1))
                      for i, p in enumerate(productions))
        subs = []
        for i in range(250):
            p = rng.choice(productions)
            selectors = {"production_id": p.id, "theatre_id": p.theatre_id,
                         "work_id": p.work_id, "person_id": p.credits[0].person_id,
                         "genre": p.genre, "city": p.city}
            chosen = {k: selectors[k] for k in rng.sample(list(selectors), rng.randint(1, 3))}
            subs.append(Subscription(str(i), **chosen, enabled=bool(i%5),
                        weekdays=frozenset(rng.sample(range(7), rng.randint(1, 7)))))
        expected = {}
        for p, show in zip(productions, shows):
            ids = frozenset(s.id for s in subs if s.matches(p, show, self.now))
            if ids:
                expected[show.key] = ids
        self.assertEqual(monitoring_plan(productions, shows, tuple(subs), self.now), expected)
