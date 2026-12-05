"""Conservative inferred pairs for the observed axis-aligned UBS layout.

Research only: never confirmed adjacency, never a live availability claim.
"""
from collections import defaultdict
from dataclasses import dataclass

from theatre_radar.ubs_scheme import SchemeEvidence, SchemeSeat


@dataclass(frozen=True)
class InferredPair:
    left: SchemeSeat
    right: SchemeSeat


def _number(seat: SchemeSeat) -> int | None:
    label = seat.number
    if not (label.isascii() and label.isdecimal() and len(label) <= 9):
        return None
    return int(label)


def inferred_pairs(scheme: SchemeEvidence, max_raw_price: int | None = None
                   ) -> tuple[InferredPair, ...]:
    """Only unit-spaced consecutive numbers in a complete straight row.

    The unit pitch is specific to the observed sample, not a UBS-wide rule.
    Include unavailable seats when deriving physical order; never bridge gaps.
    Special-condition seats are excluded until purchase constraints are known.
    """
    if max_raw_price is not None and (type(max_raw_price) is not int or max_raw_price < 0):
        raise ValueError("invalid price cap")
    rows = defaultdict(list)
    for seat in scheme.seats:
        rows[(seat.area_id, seat.area, seat.row)].append(seat)
    pairs = []
    for key in sorted(rows):
        row = rows[key]
        if len(row) < 2:
            continue
        coords = {(s.x, s.y) for s in row}
        numbers = [_number(s) for s in row]
        if len(coords) != len(row) or None in numbers or len(set(numbers)) != len(row):
            continue
        if len({s.y for s in row}) == 1:
            axis = lambda s: s.x
        elif len({s.x for s in row}) == 1:
            axis = lambda s: s.y
        else:
            continue
        ordered = sorted(row, key=axis)
        for a, b in zip(ordered, ordered[1:]):
            if axis(b) - axis(a) != 1 or abs(int(a.number) - int(b.number)) != 1:
                continue
            if any(s.unavailable != 0 or s.special or s.raw_price <= 0
                   or (max_raw_price is not None and s.raw_price > max_raw_price)
                   for s in (a, b)):
                continue
            pairs.append(InferredPair(a, b))
    return tuple(pairs)
