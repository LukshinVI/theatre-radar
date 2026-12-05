"""Offline decoding of observed UBS event summaries, never seat inventory."""
from dataclasses import dataclass
from datetime import datetime
import json

MAX_BODY = 100_000
MAX_BATCH = 100
FIELDS = frozenset({"id", "salesAvailable", "salesStatus", "totalSeatsCount",
                    "availableSeatsCount", "fewSeatsLeft", "showSeatsLeftCount",
                    "ticketNotificationAvailable"})


@dataclass(frozen=True)
class EventSummary:
    event_id: str
    received_at: datetime
    sales_available: bool
    sales_status: str
    total_seats: int
    available_seats: int

    @property
    def reports_available(self) -> bool:
        return (self.sales_status == "available" and self.sales_available
                and self.available_seats > 0)

    @property
    def reports_sold_out(self) -> bool:
        return (self.sales_status == "sold_out" and not self.sales_available
                and self.available_seats == 0)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _event_id(value):
    return (isinstance(value, str) and 1 <= len(value) <= 12
            and value.isascii() and value.isdecimal() and value[0] != "0")


def decode_summary(http_status: int, body: bytes, requested: tuple[str, ...],
                   received_at: datetime) -> tuple[EventSummary, ...] | None:
    """Atomic validation; None means unusable evidence, not zero seats.

    Receipt time is not a provider snapshot timestamp. Aggregate availability
    is provider-reported only. Never convert these summaries to inventory.Snapshot.
    """
    if (http_status != 200 or not isinstance(body, bytes) or len(body) > MAX_BODY
            or not isinstance(received_at, datetime) or received_at.utcoffset() is None
            or not isinstance(requested, tuple) or not 1 <= len(requested) <= MAX_BATCH
            or not all(_event_id(i) for i in requested)
            or len(set(requested)) != len(requested)):
        return None
    try:
        data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique)
        if not isinstance(data, dict) or set(data) != set(requested):
            return None
        result = []
        for event_id in requested:
            item = data[event_id]
            if not isinstance(item, dict) or set(item) != FIELDS:
                return None
            if type(item["id"]) is not int or str(item["id"]) != event_id:
                return None
            flags = ("salesAvailable", "fewSeatsLeft", "showSeatsLeftCount",
                     "ticketNotificationAvailable")
            if any(type(item[k]) is not bool for k in flags):
                return None
            total, available = item["totalSeatsCount"], item["availableSeatsCount"]
            status = item["salesStatus"]
            if (type(total) is not int or type(available) is not int
                    or not 0 <= available <= total <= 100_000
                    or not isinstance(status, str) or not 1 <= len(status) <= 64
                    or not status.isascii() or not status.replace("_", "").isalnum()):
                return None
            if status == "sold_out" and (item["salesAvailable"] or available != 0):
                return None
            if status == "available" and (not item["salesAvailable"] or available == 0):
                return None
            result.append(EventSummary(event_id, received_at, item["salesAvailable"],
                                       status, total, available))
        return tuple(result)
    except (ValueError, TypeError, RecursionError, OverflowError):
        return None
