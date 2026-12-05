"""Synthetic provider wire contract and deterministic response simulator.

Not a reverse-engineered interface; never sends requests to a real provider.
"""
from dataclasses import dataclass
from datetime import datetime
import json

from theatre_radar.inventory import Observation, Seat, Snapshot, Status

MAX_BYTES = 2_000_000
MAX_SEATS = 10_000
MAX_IDENTIFIER_LENGTH = 256


def _identifier(value):
    return (isinstance(value, str) and 0 < len(value) <= MAX_IDENTIFIER_LENGTH
            and bool(value.strip()) and all(c.isprintable() for c in value))


@dataclass(frozen=True)
class WireResponse:
    status: int
    body: bytes = b""


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def decode(response: WireResponse, source: str, performance: str,
           received_at: datetime) -> Observation:
    def failure(status):
        return Observation(Snapshot(source, performance, received_at, failure=status))

    if response.status in (401, 403):
        return failure(Status.BLOCKED)
    if response.status == 429:
        return failure(Status.RATE_LIMITED)
    if response.status == 202:
        return failure(Status.PENDING)
    if response.status != 200:
        return failure(Status.ERROR)
    if len(response.body) > MAX_BYTES:
        return failure(Status.UNKNOWN)
    try:
        data = json.loads(response.body.decode("utf-8"), object_pairs_hook=_unique_object)
        expected = {"source", "performance_id", "observed_at", "seats", "complete",
                    "locks_complete", "empty_means_sold_out", "layout_revision"}
        if not isinstance(data, dict) or set(data) != expected:
            raise ValueError("unexpected wire schema")
        if data["source"] != source or data["performance_id"] != performance:
            raise ValueError("wrong identity")
        for key in ("complete", "locks_complete", "empty_means_sold_out"):
            if type(data[key]) is not bool:
                raise ValueError("invalid flag")
        revision = data["layout_revision"]
        if revision is not None and not _identifier(revision):
            raise ValueError("invalid revision")
        if not isinstance(data["seats"], list) or len(data["seats"]) > MAX_SEATS:
            raise ValueError("invalid seats")
        seats = []
        for item in data["seats"]:
            if not isinstance(item, dict) or set(item) != {"id", "status", "price_kopecks"}:
                raise ValueError("invalid seat schema")
            if not _identifier(item["id"]) or item["status"] not in ("free", "locked", "sold"):
                raise ValueError("invalid seat identity")
            price = item["price_kopecks"]
            if price is not None and (type(price) is not int or price < 0):
                raise ValueError("invalid price")
            seats.append(Seat(item["id"], item["status"], price))
        stamp = datetime.fromisoformat(data["observed_at"])
        return Observation(Snapshot(source, performance, stamp, tuple(seats),
                                    data["complete"], data["locks_complete"],
                                    data["empty_means_sold_out"]), revision)
    except (ValueError, TypeError, RecursionError, OverflowError):
        return failure(Status.UNKNOWN)


class Emulator:
    """Replay fixture responses in order, independently for each performance."""
    def __init__(self, scripts: dict[tuple[str, str], tuple[WireResponse, ...]]):
        self._scripts = {key: iter(items) for key, items in scripts.items()}
        self.calls: dict[tuple[str, str], int] = {}

    def fetch(self, key: tuple[str, str], received_at: datetime) -> Observation:
        self.calls[key] = self.calls.get(key, 0) + 1
        script = self._scripts.get(key)
        response = next(script, None) if script is not None else None
        return decode(response or WireResponse(503), *key, received_at)
