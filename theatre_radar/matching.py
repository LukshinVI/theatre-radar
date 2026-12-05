"""Evaluate current ticket options against subscription constraints."""
from dataclasses import dataclass
from datetime import datetime, timedelta

from theatre_radar.emulator import Observation
from theatre_radar.geometry import Confidence, Graph
from theatre_radar.inventory import Status, validate


@dataclass(frozen=True)
class TicketFilter:
    quantity: int = 1
    max_price_kopecks: int | None = None
    adjacency: str = "any"  # any, confirmed, inferred
    sectors: frozenset[str] | None = None

    def __post_init__(self):
        if type(self.quantity) is not int or self.quantity < 1:
            raise ValueError("invalid quantity")
        if self.adjacency not in ("any", "confirmed", "inferred"):
            raise ValueError("invalid adjacency mode")
        if self.adjacency != "any" and self.quantity != 2:
            raise ValueError("adjacency currently supports pairs only")
        if self.max_price_kopecks is not None and (
            type(self.max_price_kopecks) is not int or self.max_price_kopecks < 0
        ):
            raise ValueError("invalid price cap")


@dataclass(frozen=True)
class Options:
    status: Status
    groups: tuple[tuple[str, ...], ...] = ()
    reason: str = ""


def find_options(observation: Observation, key: tuple[str, str],
                 filters: TicketFilter, now: datetime, *,
                 graph: Graph | None = None,
                 sector_by_seat: dict[str, str] | None = None,
                 max_age: timedelta = timedelta(minutes=5)) -> Options:
    snapshot = observation.snapshot
    result = validate(snapshot, *key, now, max_age)
    if result.status != Status.AVAILABLE:
        return Options(result.status, reason=result.reason)
    revision = observation.layout_revision
    layout_key = (*key, revision)
    bound = revision is not None and graph is not None and graph.key == layout_key
    if bound and not result.free <= graph.ids:
        bound = False
    if filters.sectors is not None and (
        not bound or sector_by_seat is None
        or not result.free <= sector_by_seat.keys()
    ):
        return Options(Status.AVAILABLE, reason="sector_data_unverified")
    prices = {s.id: s.price_kopecks for s in snapshot.seats}
    eligible = frozenset(
        seat for seat in result.free
        if (filters.max_price_kopecks is None or (
            prices[seat] is not None and prices[seat] <= filters.max_price_kopecks
        )) and (filters.sectors is None or sector_by_seat[seat] in filters.sectors)
    )
    if filters.adjacency != "any":
        if not bound:
            return Options(Status.AVAILABLE, reason="layout_unverified")
        edges = graph.available_pairs(layout_key, eligible,
                                     confirmed_only=filters.adjacency == "confirmed")
        groups = tuple(sorted({tuple(sorted((e.left, e.right))) for e in edges}))
        return Options(Status.AVAILABLE, groups,
                       "" if groups else "no_matching_pair")
    ordered = tuple(sorted(eligible, key=lambda s: (prices[s] is None, prices[s] or 0, s)))
    if len(ordered) < filters.quantity:
        return Options(Status.AVAILABLE, reason="insufficient_matching_seats")
    if filters.quantity == 1:
        return Options(Status.AVAILABLE, tuple((s,) for s in ordered))
    return Options(Status.AVAILABLE, (ordered[:filters.quantity],))
