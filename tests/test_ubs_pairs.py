import unittest

from theatre_radar.ubs_pairs import inferred_pairs
from theatre_radar.ubs_scheme import SchemeEvidence, SchemeSeat


def seat(i, x, y, *, number=None, area=1, row="1", unavailable=0, special=False, price=3500):
    return SchemeSeat(i, area, "Area", row, str(i) if number is None else number,
                      x, y, price, unavailable, 1, special)


def pairs(*seats, cap=None):
    return [(p.left.id, p.right.id) for p in inferred_pairs(SchemeEvidence(1, seats), cap)]


class PairTests(unittest.TestCase):
    def test_horizontal_reversed_numbers(self):
        self.assertEqual(pairs(seat(1, 2, 1), seat(2, 1, 1), seat(3, 0, 1)),
                         [(3, 2), (2, 1)])

    def test_vertical_box(self):
        self.assertEqual(pairs(seat(1, 1, 0), seat(2, 1, 1)), [(1, 2)])

    def test_no_bridge_over_gap_or_unavailable(self):
        self.assertEqual(pairs(seat(1, 0, 1), seat(2, 2, 1)), [])
        self.assertEqual(pairs(seat(1, 0, 1), seat(2, 1, 1, unavailable=1),
                               seat(3, 2, 1)), [])
        self.assertEqual(pairs(seat(1, 0, 1), seat(3, 1, 1)), [])

    def test_distinct_areas_and_rows(self):
        self.assertEqual(pairs(seat(1, 0, 1), seat(2, 1, 1, area=2)), [])
        self.assertEqual(pairs(seat(1, 0, 1), seat(2, 1, 1, row="2")), [])

    def test_ambiguous_geometry(self):
        for other in (seat(2, 0, 1), seat(2, 1, 2),
                      seat(2, 1, 1, number="1"), seat(2, 1, 1, number="A")):
            self.assertEqual(pairs(seat(1, 0, 1), other), [])

    def test_price_and_special_conditions(self):
        a, b = seat(1, 0, 1, price=1000), seat(2, 1, 1, price=2000)
        self.assertEqual(pairs(a, b, cap=2000), [(1, 2)])
        self.assertEqual(pairs(a, b, cap=1999), [])
        self.assertEqual(pairs(a, seat(2, 1, 1, special=True)), [])
        self.assertEqual(pairs(a, seat(2, 1, 1, price=0)), [])
        for cap in (True, -1, "2000"):
            with self.assertRaises(ValueError):
                pairs(a, b, cap=cap)
