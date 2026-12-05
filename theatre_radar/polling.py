"""Offline, single-owner polling admission policy. No network or background work."""
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from math import ceil

from theatre_radar.inventory import Status

Key = tuple[str, str]


def retry_after_seconds(value: str | None, received_at: datetime) -> int | None:
    """Parse delta-seconds or HTTP-date; invalid values require fallback policy."""
    if value is None or received_at.utcoffset() is None:
        return None
    value = value.strip()
    if value.isascii() and value.isdecimal():
        # Large valid delays must never be shortened into an automatic retry.
        # Treat unusually large values as a practically indefinite delay.
        return int(value) if len(value) <= 12 else 10**12
    try:
        until = parsedate_to_datetime(value)
        if until.utcoffset() is None:
            return None
        return max(0, ceil((until.astimezone(timezone.utc)
                            - received_at.astimezone(timezone.utc)).total_seconds()))
    except (ValueError, TypeError, OverflowError):
        return None


@dataclass(frozen=True)
class Policy:
    interval: int = 300
    gap: int = 5
    backoff_base: int = 60
    backoff_cap: int = 3600
    jitter: int = 15
    failure_budget: int = 5

    def __post_init__(self):
        values = (self.interval, self.gap, self.backoff_base, self.backoff_cap,
                  self.failure_budget)
        if any(type(v) is not int or v < 1 for v in values):
            raise ValueError("positive integer policy required")
        if type(self.jitter) is not int or self.jitter < 0:
            raise ValueError("invalid jitter")
        if self.backoff_cap < self.backoff_base or self.failure_budget > 32:
            raise ValueError("invalid backoff bounds")


@dataclass(frozen=True)
class Lease:
    token: int
    key: Key


@dataclass
class SourceState:
    next_at: int = 0
    failures: int = 0
    paused: bool = False
    inflight: Lease | None = None


class PollingPolicy:
    """One serialized owner; seconds from an injected monotonic clock.

    Source IDs represent rate-limit domains, not aliases for the same provider.
    Every actual request (including catalog and layout) must be admitted by the
    future transport owner; this prototype admits synthetic inventory keys only.
    """

    def __init__(self, policies: dict[str, Policy], *, max_inflight: int = 2):
        if type(max_inflight) is not int or max_inflight < 1:
            raise ValueError("invalid concurrency")
        if any(not isinstance(k, str) or not k.strip() or not isinstance(v, Policy)
               for k, v in policies.items()):
            raise ValueError("invalid source policies")
        self.policies = dict(policies)
        self.sources = {name: SourceState() for name in policies}
        self.max_inflight = max_inflight
        self.due: dict[Key, int] = {}
        self._active: dict[int, Lease] = {}
        self._sequence = 0
        self._last_now = 0

    def _time(self, now: int):
        if type(now) is not int or now < self._last_now:
            raise ValueError("monotonic integer seconds required")
        self._last_now = now

    def _jitter(self, key: Key, attempt: int) -> int:
        limit = self.policies[key[0]].jitter
        digest = sha256(repr((key, attempt)).encode()).digest()
        return int.from_bytes(digest[:8], "big") % (limit + 1)

    def reconcile(self, keys: set[Key], now: int):
        self._time(now)
        if any(not isinstance(k, tuple) or len(k) != 2
               or not all(isinstance(v, str) and v.strip() for v in k)
               or k[0] not in self.policies for k in keys):
            raise ValueError("unknown or invalid monitoring key")
        for key in self.due.keys() - keys:
            del self.due[key]
        active_keys = {lease.key for lease in self._active.values()}
        for key in keys - self.due.keys():
            # A removed/re-added in-flight performance must not be duplicated.
            delay = self.policies[key[0]].interval if key in active_keys else 0
            self.due[key] = now + delay + self._jitter(key, 0)

    def acquire(self, now: int) -> Lease | None:
        self._time(now)
        if len(self._active) >= self.max_inflight:
            return None
        candidates = ((due, key) for key, due in self.due.items()
                      if due <= now and not self.sources[key[0]].paused
                      and self.sources[key[0]].inflight is None
                      and self.sources[key[0]].next_at <= now)
        selected = min(candidates, default=None)
        if selected is None:
            return None
        _, key = selected
        self._sequence += 1
        lease = Lease(self._sequence, key)
        self._active[lease.token] = lease
        source = self.sources[key[0]]
        source.inflight = lease
        source.next_at = now + self.policies[key[0]].gap
        return lease

    def complete(self, lease: Lease, status: Status, now: int, *,
                 retry_after: int | None = None):
        self._time(now)
        if self._active.get(lease.token) != lease:
            raise ValueError("unknown or completed lease")
        if not isinstance(status, Status):
            raise ValueError("invalid status")
        if retry_after is not None and (type(retry_after) is not int or retry_after < 0):
            raise ValueError("invalid retry delay")
        source = self.sources[lease.key[0]]
        policy = self.policies[lease.key[0]]
        del self._active[lease.token]
        source.inflight = None
        source.next_at = max(source.next_at, now + policy.gap)
        if status in (Status.AVAILABLE, Status.SOLD_OUT):
            source.failures = 0
        else:
            source.failures += 1
            base = min(policy.backoff_cap,
                       policy.backoff_base * 2**min(source.failures - 1, 31))
            if status == Status.RATE_LIMITED:
                base = max(base, policy.interval)
            delay = max(base, retry_after or 0) + self._jitter(lease.key, source.failures)
            source.next_at = max(source.next_at, now + delay)
            if status == Status.BLOCKED or source.failures >= policy.failure_budget:
                source.paused = True
        if lease.key in self.due:
            self.due[lease.key] = now + policy.interval + self._jitter(lease.key, lease.token)

    def resume(self, source_id: str, now: int):
        """Explicit operator action; never shorten an existing cooldown."""
        self._time(now)
        source = self.sources[source_id]
        if source.inflight is not None:
            raise ValueError("source has in-flight work")
        source.paused = False
        source.failures = 0
