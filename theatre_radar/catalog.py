"""Deterministic matching over normalized, provider-scoped catalog records."""
from dataclasses import dataclass
from datetime import datetime, timezone
import unicodedata


def normalize(value: str) -> str:
    """Normalize spelling, not identity. No fuzzy matching or transliteration."""
    value = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
    for mark in '«»“”"':
        value = value.replace(mark, "")
    return " ".join(value.split())


@dataclass(frozen=True)
class Person:
    id: str
    names: tuple[str, ...]


def resolve_person(name: str, people: tuple[Person, ...]) -> str | None:
    query = normalize(name)
    if not query:
        return None
    ids = {p.id for p in people if any(normalize(n) == query for n in p.names)}
    return next(iter(ids)) if len(ids) == 1 else None


@dataclass(frozen=True)
class Credit:
    person_id: str
    role: str


@dataclass(frozen=True)
class Production:
    id: str
    theatre_id: str
    work_id: str
    title: str
    credits: tuple[Credit, ...] = ()
    genre: str | None = None
    city: str | None = None


@dataclass(frozen=True)
class Performance:
    source: str
    id: str
    production_id: str
    starts_at: datetime
    city: str | None = None  # Verified performance venue city overrides production default.

    @property
    def key(self) -> tuple[str, str]:
        return self.source, self.id


@dataclass(frozen=True)
class Subscription:
    id: str
    production_id: str | None = None
    theatre_id: str | None = None
    work_id: str | None = None
    person_id: str | None = None
    role: str | None = None
    genre: str | None = None
    city: str | None = None
    weekdays: frozenset[int] | None = None
    from_at: datetime | None = None
    until_at: datetime | None = None
    enabled: bool = True

    def __post_init__(self):
        selectors = (self.production_id, self.theatre_id, self.work_id, self.person_id,
                     self.genre, self.city)
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError('invalid subscription identity')
        if any(v is not None and (not isinstance(v, str) or not v.strip()) for v in selectors):
            raise ValueError('invalid selector')
        if not any(selectors):
            raise ValueError("subscription requires a catalog selector")
        if self.role and not self.person_id:
            raise ValueError("role requires person identity")
        if self.weekdays is not None and (not isinstance(self.weekdays, frozenset)
                or any(type(day) is not int or not 0 <= day <= 6 for day in self.weekdays)):
            raise ValueError("invalid weekday")
        for value in (self.from_at, self.until_at):
            if value is not None and value.utcoffset() is None:
                raise ValueError("date bounds must be timezone aware")
        if self.from_at and self.until_at and self.from_at.astimezone(timezone.utc) >= self.until_at.astimezone(timezone.utc):
            raise ValueError("invalid date window")

    def matches(self, production: Production, performance: Performance,
                now: datetime) -> bool:
        if not self.enabled or performance.production_id != production.id:
            return False
        start = performance.starts_at
        if start.utcoffset() is None or now.utcoffset() is None or start.astimezone(timezone.utc) <= now.astimezone(timezone.utc):
            return False
        for expected, actual in (
            (self.production_id, production.id), (self.theatre_id, production.theatre_id),
            (self.work_id, production.work_id), (self.genre, production.genre),
            (self.city, performance.city if performance.city is not None else production.city),
        ):
            if expected is not None and expected != actual:
                return False
        if self.person_id is not None and not any(
            c.person_id == self.person_id and (self.role is None or c.role == self.role)
            for c in production.credits
        ):
            return False
        return (
            (self.weekdays is None or start.weekday() in self.weekdays)
            and (self.from_at is None or start.astimezone(timezone.utc) >= self.from_at.astimezone(timezone.utc))
            and (self.until_at is None or start.astimezone(timezone.utc) < self.until_at.astimezone(timezone.utc))
        )


def monitoring_plan(productions: tuple[Production, ...],
                    performances: tuple[Performance, ...],
                    subscriptions: tuple[Subscription, ...],
                    now: datetime) -> dict[tuple[str, str], frozenset[str]]:
    """One check per source/performance; retain matching subscription IDs."""
    by_id = {}
    for p in productions:
        if p.id in by_id and by_id[p.id] != p:
            raise ValueError("conflicting production identity")
        by_id[p.id] = p
    if len({s.id for s in subscriptions}) != len(subscriptions):
        raise ValueError("duplicate subscription identity")
    # Each subscription is indexed by exactly one selector. Full matching still
    # applies all remaining constraints, including roles and time windows.
    index: dict[tuple[str, str], list[Subscription]] = {}
    fields = ("production_id", "person_id", "theatre_id", "work_id", "genre", "city")
    for sub in subscriptions:
        if not sub.enabled:
            continue
        selector = next((field, getattr(sub, field)) for field in fields
                        if getattr(sub, field) is not None)
        index.setdefault(selector, []).append(sub)
    seen = {}
    plan = {}
    candidates_by_production: dict[tuple[str, str | None], tuple[Subscription, ...]] = {}
    for p in performances:
        if p.key in seen:
            previous = seen[p.key]
            if (previous != p or (previous.starts_at.utcoffset() is not None
                    and p.starts_at.utcoffset() is not None
                    and previous.starts_at.astimezone(timezone.utc) != p.starts_at.astimezone(timezone.utc))):
                raise ValueError("conflicting performance identity")
            continue
        seen[p.key] = p
        production = by_id.get(p.production_id)
        if production is None:
            continue
        city = p.city if p.city is not None else production.city
        cache_key = (production.id, city)
        if cache_key not in candidates_by_production:
            selectors = {
                ("production_id", production.id), ("theatre_id", production.theatre_id),
                ("work_id", production.work_id), ("genre", production.genre),
                ("city", production.city),
            }
            selectors.update(("person_id", credit.person_id) for credit in production.credits)
            candidates_by_production[cache_key] = tuple(
                sub for selector in selectors for sub in index.get(selector, ())
            )
        matches = frozenset(s.id for s in candidates_by_production[production.id]
                            if s.matches(production, p, now))
        if matches:
            plan[p.key] = matches
    return plan
