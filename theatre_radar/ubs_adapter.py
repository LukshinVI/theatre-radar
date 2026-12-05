"""Maly/UBS request planning and offline transport integration.

No default network transport: the caller must supply an approved, bounded
transport. Returned evidence never enters the verified inventory pipeline.
"""
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
import json
from typing import Callable

from theatre_radar.ubs_replay import Capture, bind_capture
from theatre_radar.ubs_scheme import MAX_BODY as SCHEME_LIMIT
from theatre_radar.ubs_summary import EventSummary, MAX_BATCH, MAX_BODY, decode_summary

PAGE = "https://www.maly.ru/checkout/select-date?performance_id="
CORE = "https://maly.core.ubsystem.ru/uiapi/event/"
PAGE_LIMIT = 2_000_000


def valid_id(value):
    return (isinstance(value, str) and 1 <= len(value) <= 12
            and value.isascii() and value.isdecimal() and value[0] != "0")


@dataclass(frozen=True)
class RequestPlan:
    method: str
    url: str
    content_type: str
    limit: int
    body: bytes | None = None
    page: str | None = None


@dataclass(frozen=True)
class Response:
    status: int
    content_type: str
    body: bytes
    received_at: datetime


Transport = Callable[[RequestPlan], Response]


class SourceFailure(Exception):
    """Sanitized source failure, never an empty inventory result."""


def _id(value):
    if not valid_id(value):
        raise ValueError("invalid numeric provider identity")
    return value


class _Playbill(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        values = [v for k, v in attrs if k == "data-hwm-event-id"]
        if not values:
            return
        if len(values) != 1 or not valid_id(values[0]):
            raise ValueError("invalid playbill event identity")
        self.ids.add(values[0])
        if len(self.ids) > MAX_BATCH:
            raise ValueError("playbill exceeds local batch bound")


def discover_ids(body: bytes) -> tuple[str, ...] | None:
    """Extract observed event references, not dates, cities or sale status."""
    if not isinstance(body, bytes) or len(body) > PAGE_LIMIT:
        return None
    try:
        parser = _Playbill()
        parser.feed(body.decode("utf-8"))
        parser.close()
        return tuple(sorted(parser.ids, key=int)) or None
    except (ValueError, RecursionError):
        return None


class MalyAdapter:
    """Single bounded request per method; no retries, scheduling or live sender."""

    def __init__(self, transport: Transport):
        self.transport = transport

    def _read(self, plan: RequestPlan) -> Response:
        result = self.transport(plan)
        if not isinstance(result, Response):
            raise SourceFailure("invalid transport response")
        if result.status != 200:
            raise SourceFailure("http_" + str(result.status) if type(result.status) is int
                                and 100 <= result.status <= 599 else "invalid_status")
        if (result.content_type != plan.content_type or not isinstance(result.body, bytes)
                or len(result.body) > plan.limit or not isinstance(result.received_at, datetime)
                or result.received_at.utcoffset() is None):
            raise SourceFailure("response_contract")
        return result

    def discover(self, production_id: str) -> tuple[str, ...]:
        result = self._read(RequestPlan("GET", PAGE + _id(production_id), "text/html", PAGE_LIMIT))
        ids = discover_ids(result.body)
        if ids is None:
            raise SourceFailure("unverified_playbill")
        return ids

    def summaries(self, production_id: str, events: tuple[str, ...]) -> tuple[EventSummary, ...]:
        page = PAGE + _id(production_id)
        if (not isinstance(events, tuple) or not 1 <= len(events) <= MAX_BATCH
                or not all(valid_id(e) for e in events) or len(set(events)) != len(events)):
            raise ValueError("invalid event batch")
        body = json.dumps({"ids": list(events)}, separators=(",", ":")).encode()
        response = self._read(RequestPlan("POST", CORE + "sale-status", "application/json",
                                          MAX_BODY, body, page))
        summaries = decode_summary(response.status, response.body, events, response.received_at)
        if summaries is None:
            raise SourceFailure("summary_contract")
        return summaries

    def scheme(self, summary: EventSummary) -> Capture:
        if not isinstance(summary, EventSummary) or not summary.reports_available:
            raise ValueError("positive summary required")
        event = _id(summary.event_id)
        response = self._read(RequestPlan("GET", CORE + "scheme?id=" + event,
                                          "application/json", SCHEME_LIMIT,
                                          page="https://www.maly.ru/buy-tickets#/event/" + event))
        capture = bind_capture("maly-ubs", event, summary, response.status,
                               response.body, response.received_at)
        if capture is None:
            raise SourceFailure("scheme_contract")
        return capture
