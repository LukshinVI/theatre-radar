"""Conservative adjacency on complete, provider-normalized layouts."""
from dataclasses import dataclass
from enum import Enum
from math import hypot, isfinite


class Confidence(str, Enum):
    CONFIRMED = 'confirmed'
    INFERRED = 'inferred'


@dataclass(frozen=True)
class Position:
    id: str
    sector: str
    row: str
    order: int  # Verified physical row order, not printed seat number.
    x: float
    y: float
    segment: str = ''


@dataclass(frozen=True)
class Layout:
    key: tuple[str, str, str]  # Source, performance, layout revision.
    seats: tuple[Position, ...]
    complete: bool = False
    ordered: bool = False
    pitch: float | None = None  # Verified typical spacing in coordinate units.
    explicit_edges: tuple[tuple[str, str], ...] | None = None


@dataclass(frozen=True)
class Edge:
    left: str
    right: str
    confidence: Confidence


@dataclass(frozen=True)
class Graph:
    key: tuple[str, str, str]
    ids: frozenset[str]
    edges: tuple[Edge, ...]
    sectors: tuple[tuple[str, str], ...] = ()

    def available_pairs(self, key: tuple[str, str, str], free: frozenset[str],
                        *, confirmed_only: bool = True) -> tuple[Edge, ...]:
        if key != self.key or not free <= self.ids:
            return ()
        return tuple(e for e in self.edges if e.left in free and e.right in free
                     and (not confirmed_only or e.confidence == Confidence.CONFIRMED))


def build_graph(layout: Layout) -> Graph | None:
    if layout.complete is not True or not layout.seats or len(layout.key) != 3:
        return None
    if any(not isinstance(k, str) or not k.strip() for k in layout.key):
        return None
    by_id: dict[str, Position] = {}
    rows: dict[tuple[str, str], list[Position]] = {}
    for p in layout.seats:
        if (any(not isinstance(v, str) or not v.strip() for v in (p.id, p.sector, p.row))
                or p.id in by_id or type(p.order) is not int
                or not isinstance(p.segment, str)
                or any(type(v) not in (int, float) or not isfinite(v) for v in (p.x, p.y))):
            return None
        by_id[p.id] = p
        rows.setdefault((p.sector, p.row), []).append(p)
    edges: list[Edge] = []
    if layout.explicit_edges is not None:
        seen: set[tuple[str, str]] = set()
        for a, b in layout.explicit_edges:
            if a == b or a not in by_id or b not in by_id:
                return None
            p, q = by_id[a], by_id[b]
            if (p.sector, p.row, p.segment) != (q.sector, q.row, q.segment):
                return None
            pair = tuple(sorted((a, b)))
            if pair in seen:
                return None
            seen.add(pair)
            edges.append(Edge(*pair, Confidence.CONFIRMED))
    elif layout.ordered is True and type(layout.pitch) in (int, float):
        pitch = layout.pitch
        if not isfinite(pitch) or pitch <= 0:
            return None
        for row in rows.values():
            row.sort(key=lambda p: p.order)
            if len({p.order for p in row}) != len(row):
                return None
            for p, q in zip(row, row[1:]):
                distance = hypot(q.x - p.x, q.y - p.y)
                if (q.order == p.order + 1 and p.segment == q.segment
                        and 0.6 * pitch <= distance <= 1.4 * pitch):
                    edges.append(Edge(p.id, q.id, Confidence.INFERRED))
    return Graph(layout.key, frozenset(by_id), tuple(edges),
                 tuple((p.id, p.sector) for p in layout.seats))
