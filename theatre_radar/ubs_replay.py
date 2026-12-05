"""Offline event-bound research evidence and changes between captures.

Not a live source adapter. Receipt time is local evidence, not provider freshness.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json

from theatre_radar.ubs_scheme import SchemeEvidence, decode_scheme
from theatre_radar.ubs_summary import EventSummary


def _utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("timezone-aware time required")
    return value.astimezone(timezone.utc)


def layout_fingerprint(scheme: SchemeEvidence) -> str:
    """Fingerprint geometry, not inventory or a provider revision."""
    rows = sorted((s.id, s.area_id, s.area, s.row, s.number, float(s.x), float(s.y))
                  for s in scheme.seats)
    payload = json.dumps([scheme.scheme_id, rows], ensure_ascii=False,
                         separators=(",", ":"), allow_nan=False)
    return sha256(payload.encode()).hexdigest()


@dataclass(frozen=True)
class Capture:
    source: str
    event_id: str
    received_at: datetime
    scheme: SchemeEvidence
    layout_digest: str


def bind_capture(source: str, requested_event: str, summary: EventSummary,
                 status: int, body: bytes, received_at: datetime,
                 max_summary_age: timedelta = timedelta(minutes=5)) -> Capture | None:
    """Bind caller-supplied request context to a decoded scheme.

    The response itself does not echo event identity. No claim of live freshness
    or complete lock state follows. Counts may differ between the two receipts.
    """
    if (not isinstance(source, str) or not source.strip()
            or not isinstance(summary, EventSummary)
            or requested_event != summary.event_id or not summary.reports_available):
        return None
    try:
        if not timedelta(0) <= _utc(received_at) - _utc(summary.received_at) <= max_summary_age:
            return None
    except (ValueError, TypeError, OverflowError):
        return None
    scheme = decode_scheme(status, body, summary.total_seats)
    if scheme is None:
        return None
    return Capture(source, requested_event, _utc(received_at), scheme,
                   layout_fingerprint(scheme))


@dataclass(frozen=True)
class Changes:
    returned: frozenset[int]
    unavailable: frozenset[int]
    price_changed: frozenset[int]
    special_changed: frozenset[int]


def compare_captures(previous: Capture, current: Capture) -> Changes | None:
    """Never infer a return on layout replacement, stale capture or wrong event."""
    if ((previous.source, previous.event_id, previous.layout_digest)
            != (current.source, current.event_id, current.layout_digest)
            or _utc(current.received_at) <= _utc(previous.received_at)):
        return None
    old = {s.id: s for s in previous.scheme.seats}
    new = {s.id: s for s in current.scheme.seats}
    if old.keys() != new.keys():
        return None
    returned = frozenset(i for i in old if old[i].unavailable == 1 and new[i].unavailable == 0)
    unavailable = frozenset(i for i in old if old[i].unavailable == 0 and new[i].unavailable == 1)
    prices = frozenset(i for i in old if old[i].raw_price != new[i].raw_price)
    special = frozenset(i for i in old if old[i].special != new[i].special)
    return Changes(returned, unavailable, prices, special)
