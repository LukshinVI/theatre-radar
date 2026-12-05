"""Offline research decoder for the observed flat UBS scheme format.

No network, no booking, no provider-neutral inventory promotion.
"""
from collections import Counter
from dataclasses import dataclass
import json
from math import isfinite

MAX_BODY = 5_000_000
MAX_SEATS = 10_000


@dataclass(frozen=True)
class SchemeSeat:
    id: int
    area_id: int
    area: str
    row: str
    number: str
    x: float
    y: float
    raw_price: int
    unavailable: int
    price_area_id: int | None
    special: bool


@dataclass(frozen=True)
class SchemeEvidence:
    scheme_id: int
    seats: tuple[SchemeSeat, ...]

    @property
    def reported_free_count(self) -> int:
        return sum(s.unavailable == 0 for s in self.seats)


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def _integer(value, minimum=0, maximum=2**53-1):
    return type(value) is int and minimum <= value <= maximum


def _label(value):
    return (isinstance(value, str) and 0 < len(value) <= 256
            and bool(value.strip()) and all(c.isprintable() for c in value))


def decode_scheme(status: int, body: bytes, expected_total: int) -> SchemeEvidence | None:
    """Validate observed fields and reconcile positive price categories.

    expected_total is an independently observed event total, not a free count.
    The body does not echo event identity or inventory time. Prices remain raw.
    A valid result is research evidence only, not verified purchasable inventory.
    """
    if (status != 200 or not isinstance(body, bytes) or len(body) > MAX_BODY
            or not _integer(expected_total, 1, MAX_SEATS)):
        return None
    try:
        data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique)
        if not isinstance(data, dict) or not _integer(data["hallSchemeId"], 1):
            return None
        scheme = data["hallSchemeId"]
        if (data["sectorsOnly"] is not False
                or any(data[k] != [] for k in ("sectors", "sectorsWithoutSeats", "sectorsMenu"))
                or not isinstance(data["seats"], list) or len(data["seats"]) != expected_total
                or not isinstance(data["priceAreaSummary"], list)
                or len(data["priceAreaSummary"]) > MAX_SEATS):
            return None
        seats, ids = [], set()
        totals, free = Counter(), Counter()
        for item in data["seats"]:
            sid, area = item["id"], item["hall_scheme_area_id"]
            category, price = item["priceAreaId"], item["price"]
            unavailable = item["unavailable"]
            if (not _integer(sid, 1) or sid in ids or not _integer(area, 1)
                    or not _integer(item["hall_scheme_id"], 1)
                    or item["hall_scheme_id"] != scheme
                    or not all(_label(item[k]) for k in ("areaTitle", "row", "seat"))
                    or not all(type(item[k]) in (int, float) and isfinite(item[k])
                               for k in ("pos_x", "pos_y"))
                    or not _integer(price) or not _integer(unavailable, 0, 1)
                    or (category is not None and not _integer(category))
                    or not all(_integer(item[k], 0, 1) for k in ("wheelchair", "reduced_visibility"))
                    or not isinstance(item["sale_group_seats"], list)
                    or (item["sale_group_id"] is not None
                        and not _integer(item["sale_group_id"], 1))):
                return None
            if price > 0:
                if not _integer(category, 1):
                    return None
                totals[category, price] += 1
                free[category, price] += int(unavailable == 0)
            elif unavailable == 0:
                return None
            special = bool(item["wheelchair"] or item["reduced_visibility"]
                           or item["sale_group_id"] is not None or item["sale_group_seats"])
            seats.append(SchemeSeat(sid, area, item["areaTitle"], item["row"],
                                    item["seat"], item["pos_x"], item["pos_y"],
                                    price, unavailable, category, special))
            ids.add(sid)
        categories = set()
        for item in data["priceAreaSummary"]:
            cid, price = item["id"], item["price"]
            total, available = item["total"], item["available"]
            if (not _integer(cid, 1) or cid in categories or not _integer(price, 1)
                    or not _integer(total, 1, expected_total)
                    or not _integer(available, 0, total)
                    or totals.pop((cid, price), 0) != total
                    or free.pop((cid, price), 0) != available):
                return None
            categories.add(cid)
        if totals or free:
            return None
        return SchemeEvidence(scheme, tuple(seats))
    except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
        return None
