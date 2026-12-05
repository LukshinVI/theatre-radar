import unittest
from dataclasses import replace
from math import cos, sin

from theatre_radar.geometry import Confidence, Layout, Position, build_graph


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.key = ('mock', 'performance', 'layout-1')
        self.seats = tuple(Position(str(n), 'stalls', 'A', i, x, 0)
                           for i, (n, x) in enumerate([(1, 0), (3, 10), (5, 20), (6, 50)]))
        self.layout = Layout(self.key, self.seats, True, True, 10)

    def pairs(self, layout=None, free=None, confirmed=False):
        graph = build_graph(layout or self.layout)
        return graph.available_pairs(graph.key, free if free is not None else graph.ids,
                                     confirmed_only=confirmed)

    def test_odd_numbering_and_aisle(self):
        self.assertEqual([(e.left, e.right) for e in self.pairs()], [('1', '3'), ('3', '5')])

    def test_inference_is_opt_in(self):
        self.assertEqual(self.pairs(confirmed=True), ())
        self.assertTrue(all(e.confidence == Confidence.INFERRED for e in self.pairs()))

    def test_occupied_middle_seat(self):
        self.assertEqual(self.pairs(free=frozenset({'1', '5'})), ())

    def test_explicit_edges(self):
        layout = replace(self.layout, explicit_edges=(('1', '3'),))
        self.assertEqual(self.pairs(layout, confirmed=True)[0].confidence, Confidence.CONFIRMED)

    def test_explicit_empty_is_not_inferred(self):
        self.assertEqual(self.pairs(replace(self.layout, explicit_edges=())), ())

    def test_invalid_edges(self):
        for edges in ((('1', '1'),), (('1', 'missing'),), (('1', '3'), ('3', '1'))):
            with self.subTest(edges=edges):
                self.assertIsNone(build_graph(replace(self.layout, explicit_edges=edges)))

    def test_separate_segments(self):
        seats = (self.seats[0], replace(self.seats[1], segment='other'))
        self.assertEqual(self.pairs(replace(self.layout, seats=seats)), ())
        self.assertIsNone(build_graph(replace(self.layout, seats=seats,
                                              explicit_edges=(('1', '3'),))))

    def test_separate_rows_and_sectors(self):
        for changed in (replace(self.seats[1], row='B'), replace(self.seats[1], sector='box')):
            self.assertEqual(self.pairs(replace(self.layout, seats=(self.seats[0], changed))), ())

    def test_incomplete_or_unordered(self):
        self.assertIsNone(build_graph(replace(self.layout, complete=False)))
        self.assertEqual(self.pairs(replace(self.layout, ordered=False)), ())
        self.assertEqual(self.pairs(replace(self.layout, pitch=None)), ())

    def test_bad_geometry(self):
        for seats in ((self.seats[0], self.seats[0]),
                      (self.seats[0], replace(self.seats[1], order=0)),
                      (replace(self.seats[0], x=float('nan')),)):
            self.assertIsNone(build_graph(replace(self.layout, seats=seats)))

    def test_curved_row(self):
        seats = tuple(Position(str(i), 'box', 'A', i, 100*cos(i/10), 100*sin(i/10))
                      for i in range(10))
        self.assertEqual(len(self.pairs(replace(self.layout, seats=seats))), 9)

    def test_wrong_layout_or_unknown_seat(self):
        graph = build_graph(self.layout)
        self.assertEqual(graph.available_pairs(('mock', 'performance', 'layout-2'), graph.ids,
                                               confirmed_only=False), ())
        self.assertEqual(graph.available_pairs(self.key, graph.ids | {'unknown'},
                                               confirmed_only=False), ())

    def test_large_layout(self):
        for count in (500, 1500, 5000):
            seats = tuple(Position(str(i), 'stalls', str(i//50), i%50, 10*(i%50), 10*(i//50))
                          for i in range(count))
            self.assertEqual(len(self.pairs(replace(self.layout, seats=seats))), count-count//50)

    def test_explicit_edge_cannot_skip_verified_position(self):
        self.assertIsNone(build_graph(replace(self.layout, explicit_edges=(('1', '5'),))))

    def test_malformed_edge_and_key(self):
        for edges in ((('1',),), (([], '3'),), ('13',)):
            with self.subTest(edges=edges):
                self.assertIsNone(build_graph(replace(self.layout, explicit_edges=edges)))
        self.assertIsNone(build_graph(replace(self.layout, key='abc')))

    def test_explicit_degree_cannot_exceed_two(self):
        self.assertIsNone(build_graph(replace(self.layout, ordered=False,
            explicit_edges=(('1', '3'), ('1', '5'), ('1', '6')))))
