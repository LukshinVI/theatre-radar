"""Synthetic fixtures; no captured provider payloads."""
import copy
import json
import unittest

from theatre_radar.ubs_scheme import MAX_BODY, decode_scheme


class SchemeTests(unittest.TestCase):
    def fixture(self):
        def seat(i, price=3500, unavailable=0, category=4):
            return {"id": i, "hall_scheme_id": 8, "hall_scheme_area_id": 1,
                    "areaTitle": "Stalls", "row": "1", "seat": str(i),
                    "pos_x": float(i), "pos_y": 1.5, "price": price,
                    "unavailable": unavailable, "priceAreaId": category,
                    "wheelchair": 0, "reduced_visibility": 0,
                    "sale_group_id": None, "sale_group_seats": []}
        return {"hallSchemeId": 8, "sectorsOnly": False, "sectors": [],
                "sectorsWithoutSeats": [], "sectorsMenu": [],
                "seats": [seat(1), seat(2), seat(3, unavailable=1),
                          seat(4, price=0, unavailable=1, category=None)],
                "priceAreaSummary": [{"id": 4, "price": 3500, "total": 3, "available": 2}]}

    def decode(self, value, total=4, status=200):
        return decode_scheme(status, json.dumps(value).encode(), total)

    def test_flat_scheme_with_unpriced_unavailable(self):
        result = self.decode(self.fixture())
        self.assertEqual(result.scheme_id, 8)
        self.assertEqual(result.reported_free_count, 2)
        self.assertEqual(result.seats[0].raw_price, 3500)
        self.assertEqual(result.seats[-1].raw_price, 0)

    def test_special_conditions_preserved(self):
        for key, value in (("wheelchair", 1), ("reduced_visibility", 1),
                           ("sale_group_id", 9), ("sale_group_seats", [2])):
            data = self.fixture()
            data["seats"][0][key] = value
            self.assertTrue(self.decode(data).seats[0].special)

    def test_reject_incomplete_or_unsupported_layout(self):
        for key, value in (("sectorsOnly", True), ("sectors", [{}]),
                           ("sectorsMenu", None), ("sectorsWithoutSeats", [{}]),
                           ("hallSchemeId", True), ("seats", []),
                           ("priceAreaSummary", [])):
            data = self.fixture()
            data[key] = value
            self.assertIsNone(self.decode(data))
        self.assertIsNone(self.decode(self.fixture(), total=3))

    def test_reject_invalid_seat_fields(self):
        for key, value in (("id", 2), ("id", True), ("hall_scheme_id", 9),
                           ("hall_scheme_area_id", None), ("areaTitle", ""),
                           ("row", " "), ("seat", None), ("pos_x", float("nan")),
                           ("pos_y", True), ("price", -1), ("price", 0),
                           ("unavailable", True), ("unavailable", 2),
                           ("priceAreaId", None), ("priceAreaId", "4"),
                           ("wheelchair", 2), ("reduced_visibility", False),
                           ("sale_group_id", 0), ("sale_group_seats", None)):
            data = self.fixture()
            data["seats"][0][key] = value
            self.assertIsNone(self.decode(data), key)
        data = self.fixture()
        del data["seats"][0]["price"]
        self.assertIsNone(self.decode(data))

    def test_reject_category_disagreement(self):
        for key, value in (("id", 5), ("price", 0), ("price", 5000),
                           ("total", 4), ("total", True), ("available", 1),
                           ("available", 4)):
            data = self.fixture()
            data["priceAreaSummary"][0][key] = value
            self.assertIsNone(self.decode(data), key)
        data = self.fixture()
        data["priceAreaSummary"].append(copy.deepcopy(data["priceAreaSummary"][0]))
        self.assertIsNone(self.decode(data))

    def test_wire_failures(self):
        for status in (403, 429, 500):
            self.assertIsNone(self.decode(self.fixture(), status=status))
        for body in (b"<html>", b"\xff", b"x"*(MAX_BODY+1),
                     b'{"a":1,"a":2}', b"["*5000+b"]"*5000):
            self.assertIsNone(decode_scheme(200, body, 4))
        for total in (0, True, 10001):
            self.assertIsNone(self.decode(self.fixture(), total=total))
