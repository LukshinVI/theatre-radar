"""Provider-neutral inventory contract; no live provider mapping is implied."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum


class Status(str, Enum):
    AVAILABLE = 'AVAILABLE'
    SOLD_OUT = 'SOLD_OUT'
    UNKNOWN = 'UNKNOWN'
    PENDING = 'PENDING'
    BLOCKED = 'BLOCKED'
    RATE_LIMITED = 'RATE_LIMITED'
    ERROR = 'ERROR'


@dataclass(frozen=True)
class Seat:
    id: str
    status: str
    price_kopecks: int | None = None


@dataclass(frozen=True)
class Snapshot:
    source: str
    performance_id: str
    observed_at: datetime
    seats: tuple[Seat, ...] = ()
    complete: bool = False
    locks_complete: bool = False
    empty_means_sold_out: bool = False
    failure: Status | None = None


@dataclass(frozen=True)
class Observation:
    snapshot: Snapshot
    layout_revision: str | None = None


@dataclass(frozen=True)
class Result:
    status: Status
    free: frozenset[str] = frozenset()
    reason: str = ''


def validate(snapshot: Snapshot, source: str, performance: str,
             now: datetime, max_age: timedelta) -> Result:
    def unknown(reason: str) -> Result:
        return Result(Status.UNKNOWN, reason=reason)

    if not all(isinstance(v, str) and v.strip() for v in (source, performance)) or (
        snapshot.source, snapshot.performance_id
    ) != (source, performance):
        return unknown('identity')
    if (not isinstance(snapshot.observed_at, datetime) or not isinstance(now, datetime)
            or snapshot.observed_at.utcoffset() is None or now.utcoffset() is None):
        return unknown('timezone')
    if not timedelta(0) <= now.astimezone(timezone.utc) - snapshot.observed_at.astimezone(timezone.utc) <= max_age:
        return unknown('freshness')
    if snapshot.failure is not None:
        if isinstance(snapshot.failure, Status) and snapshot.failure in {
            Status.UNKNOWN, Status.PENDING, Status.BLOCKED,
            Status.RATE_LIMITED, Status.ERROR,
        }:
            return Result(snapshot.failure, reason='source_failure')
        return unknown('invalid_failure')
    if snapshot.complete is not True or snapshot.locks_complete is not True:
        return unknown('incomplete')
    ids: set[str] = set()
    free: set[str] = set()
    if not isinstance(snapshot.seats, tuple):
        return unknown('seat_contract')
    for seat in snapshot.seats:
        if (not isinstance(seat, Seat) or not isinstance(seat.id, str) or not seat.id.strip()
                or seat.id in ids or seat.status not in ('free', 'locked', 'sold')):
            return unknown('seat_contract')
        price = seat.price_kopecks
        if price is not None and (type(price) is not int or price < 0):
            return unknown('price')
        ids.add(seat.id)
        if seat.status == 'free':
            free.add(seat.id)
    if free:
        return Result(Status.AVAILABLE, frozenset(free))
    if snapshot.empty_means_sold_out is not True:
        return unknown('empty_semantics_unverified')
    return Result(Status.SOLD_OUT)


@dataclass
class State:
    source: str
    performance_id: str
    last_good: Result | None = None
    last_good_at: datetime | None = None
    last_observed_at: datetime | None = None
    health: Status = Status.UNKNOWN

    def apply(self, snapshot: Snapshot, now: datetime,
              max_age: timedelta = timedelta(minutes=5)) -> frozenset[str]:
        """Only validated observations may update inventory; ignore old results."""
        result = validate(snapshot, self.source, self.performance_id, now, max_age)
        if result.reason in {'identity', 'timezone', 'freshness'}:
            return frozenset()
        observed = snapshot.observed_at.astimezone(timezone.utc)
        if self.last_observed_at is not None and observed <= self.last_observed_at:
            return frozenset()
        self.last_observed_at = observed
        self.health = result.status
        if result.status not in {Status.AVAILABLE, Status.SOLD_OUT}:
            return frozenset()
        old = self.last_good.free if self.last_good else frozenset()
        self.last_good = result
        self.last_good_at = observed
        return result.free - old

    def current(self, now: datetime, max_age: timedelta = timedelta(minutes=5)) -> Result:
        """Never present historical inventory as current after failure or expiry."""
        if self.health not in {Status.AVAILABLE, Status.SOLD_OUT}:
            return Result(self.health, reason='source_not_healthy')
        if (self.last_good is None or self.last_good_at is None or now.utcoffset() is None
                or not timedelta(0) <= now.astimezone(timezone.utc) - self.last_good_at <= max_age):
            return Result(Status.UNKNOWN, reason='freshness')
        return self.last_good
