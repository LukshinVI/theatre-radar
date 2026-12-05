"""Offline transactional reconciliation and notification intent planning.

Inputs are trusted normalized observations, never raw UBS research captures.
No transport or external send is implemented.
"""
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import json

from theatre_radar.catalog import Credit, Performance, Production
from theatre_radar.geometry import Confidence, Edge, Graph
from theatre_radar.inventory import Observation, Seat, Snapshot, Status, validate
from theatre_radar.matching import find_options

MAX_AGE = timedelta(minutes=5)
HEALTHY = {Status.AVAILABLE, Status.SOLD_OUT}
MAX_DOCUMENT = 5_000_000
MAX_GROUPS = 20_000


def _utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("timezone-aware time required")
    return value.astimezone(timezone.utc)


def _stamp(value):
    return _utc(value).isoformat(timespec="microseconds")


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _pack(production, performance, observation, graph):
    snapshot = asdict(observation.snapshot)
    snapshot["observed_at"] = _stamp(observation.snapshot.observed_at)
    perf = asdict(performance)
    perf["starts_at"] = performance.starts_at.isoformat()
    layout = None
    if graph is not None:
        layout = asdict(graph)
        layout["ids"] = sorted(graph.ids)
    document = _json({"production": asdict(production), "performance": perf,
                      "snapshot": snapshot, "layout_revision": observation.layout_revision,
                      "graph": layout})
    if len(document.encode()) > MAX_DOCUMENT:
        raise ValueError("event document exceeds local bound")
    return document


def _unpack(document):
    data = json.loads(document)
    p, e, s, g = (data[k] for k in ("production", "performance", "snapshot", "graph"))
    p["credits"] = tuple(Credit(**c) for c in p["credits"])
    e["starts_at"] = datetime.fromisoformat(e["starts_at"])
    s["observed_at"] = datetime.fromisoformat(s["observed_at"])
    s["seats"] = tuple(Seat(**seat) for seat in s["seats"])
    if g is not None:
        g["key"] = tuple(g["key"])
        g["ids"] = frozenset(g["ids"])
        g["edges"] = tuple(Edge(x["left"], x["right"], Confidence(x["confidence"]))
                           for x in g["edges"])
        g["sectors"] = tuple(tuple(x) for x in g["sectors"])
    return (Production(**p), Performance(**e),
            Observation(Snapshot(**s), data["layout_revision"]),
            Graph(**g) if g is not None else None)


def _suspend(db, key, owner=None):
    sql = """UPDATE outbox SET status='suspended',revision=revision+1
             WHERE source=? AND performance=? AND status='pending'"""
    if owner is None:
        db.execute(sql, key)
    else:
        db.execute(sql+" AND owner=?", (*key, owner))


def _cancel(db, owner, key):
    db.execute("""UPDATE outbox SET status='cancelled',body=NULL,revision=revision+1
                  WHERE owner=? AND source=? AND performance=?
                    AND status IN ('pending','suspended')""", (owner, *key))


def _evaluate(store, owner, production, performance, observation, graph, now):
    db, key = store.db, performance.key
    groups = {}
    prices = {s.id: s.price_kopecks for s in observation.snapshot.seats}
    for saved in store.list(owner):
        if not saved.selector.matches(production, performance, now):
            continue
        options = find_options(observation, key, saved.tickets, now,
                               graph=graph, max_age=MAX_AGE)
        for i, group in enumerate(options.groups):
            group = tuple(sorted(group))
            signature = _json([observation.layout_revision, [[s, prices[s]] for s in group]])
            if signature not in groups:
                if len(groups) >= MAX_GROUPS:
                    raise ValueError("recipient option bound exceeded")
                groups[signature] = {"seats": list(group),
                                     "prices_kopecks": [prices[s] for s in group],
                                     "subscriptions": [], "adjacency": None}
            option = groups[signature]
            option["subscriptions"].append([saved.selector.id, saved.revision])
            if options.adjacency_confidence:
                confidence = options.adjacency_confidence[i].value
                if option["adjacency"] != "confirmed":
                    option["adjacency"] = confidence
    previous = db.execute("SELECT groups_json FROM eligibility WHERE owner=? AND source=? AND performance=?",
                          (owner, *key)).fetchone()
    old = set(json.loads(previous[0])) if previous else set()
    new = groups.keys() - old
    if groups:
        db.execute("""INSERT INTO eligibility VALUES (?,?,?,?)
                      ON CONFLICT(owner,source,performance) DO UPDATE SET groups_json=excluded.groups_json""",
                   (owner, *key, _json(sorted(groups))))
    elif previous:
        db.execute("DELETE FROM eligibility WHERE owner=? AND source=? AND performance=?", (owner, *key))

    notice = db.execute("SELECT revision,status,body FROM outbox WHERE owner=? AND source=? AND performance=?",
                        (owner, *key)).fetchone()
    outstanding = notice is not None and notice[1] in ("pending", "suspended")
    if not groups:
        _cancel(db, owner, key)
        return
    if not new and not outstanding:
        return
    # Prefer new eligibility, otherwise keep a still-eligible unsent option.
    previous_signature = json.loads(notice[2])["signature"] if outstanding else None
    if not new and previous_signature in groups:
        chosen = previous_signature
    else:
        def rank(signature):
            values = groups[signature]["prices_kopecks"]
            return (any(v is None for v in values), sum(v or 0 for v in values), signature)
        chosen = min(new or groups.keys(), key=rank)
    body = _json({"signature": chosen, "option": groups[chosen],
                  "title": production.title, "theatre": production.theatre_id,
                  "starts_at": performance.starts_at.isoformat(),
                  "observed_at": _stamp(observation.snapshot.observed_at)})
    stamp = _stamp(observation.snapshot.observed_at)
    db.execute("""INSERT INTO outbox VALUES (?,?,?,1,?,'pending',?)
                  ON CONFLICT(owner,source,performance) DO UPDATE SET
                    revision=outbox.revision+1,stamp=excluded.stamp,status='pending',body=excluded.body""",
               (owner, *key, stamp, body))


def refresh_owner(store, owner, now):
    """Called inside the subscription transaction; never use historical inventory."""
    now = _utc(now)
    db = store.db
    if not any(s.selector.enabled for s in store.list(owner)):
        db.execute("DELETE FROM eligibility WHERE owner=?", (owner,))
        db.execute("""UPDATE outbox SET status='cancelled',revision=revision+1,body=NULL
                      WHERE owner=? AND status IN ('pending','suspended')""", (owner,))
        return
    for source, performance, document in db.execute(
            "SELECT source,performance,current_json FROM events").fetchall():
        if document is None:
            _suspend(db, (source, performance), owner)
            continue
        p, e, observation, graph = _unpack(document)
        if validate(observation.snapshot, source, performance, now, MAX_AGE).status not in HEALTHY:
            _suspend(db, (source, performance), owner)
            continue
        _evaluate(store, owner, p, e, observation, graph, now)


def apply_observation(store, production: Production, performance: Performance,
                      observation: Observation, now: datetime, *, graph: Graph | None = None) -> bool:
    """Atomically store new normalized evidence and reconcile all relevant owners.

    Strictly increasing observation timestamps; failures suspend unsent intents
    without erasing last good eligibility. Historical state is not current.
    """
    now = _utc(now)
    _utc(performance.starts_at)
    key = performance.key
    if production.id != performance.production_id:
        raise ValueError("catalog identity mismatch")
    result = validate(observation.snapshot, *key, now, MAX_AGE)
    if result.reason in ("identity", "timezone", "freshness"):
        return False
    stamp = _stamp(observation.snapshot.observed_at)
    document = (_pack(production, performance, observation, graph)
                if result.status in HEALTHY else None)
    db = store.db
    with store.transaction():
        old = db.execute("SELECT stamp FROM events WHERE source=? AND performance=?", key).fetchone()
        if old is not None and stamp <= old[0]:
            return False
        db.execute("""INSERT INTO events VALUES (?,?,?,?,?,?)
                      ON CONFLICT(source,performance) DO UPDATE SET
                      stamp=excluded.stamp,status=excluded.status,current_json=excluded.current_json,
                      last_good_json=coalesce(excluded.last_good_json,events.last_good_json)""",
                   (*key, stamp, result.status.value, document, document))
        if document is None:
            _suspend(db, key)
        else:
            owners = db.execute("""SELECT DISTINCT owner FROM subscriptions WHERE deleted=0
                                   UNION SELECT owner FROM eligibility WHERE source=? AND performance=?""",
                                key).fetchall()
            for (owner,) in owners:
                _evaluate(store, owner, production, performance, observation, graph, now)
    return True


def current_status(store, key, now):
    row = store.db.execute("SELECT status,stamp FROM events WHERE source=? AND performance=?", key).fetchone()
    if row is None:
        return Status.UNKNOWN
    status, stamp = Status(row[0]), datetime.fromisoformat(row[1])
    if not timedelta(0) <= _utc(now) - stamp <= MAX_AGE:
        return Status.UNKNOWN
    return status


@dataclass(frozen=True)
class Notice:
    owner: str
    source: str
    performance: str
    revision: int
    payload: dict


def pending(store, now: datetime) -> tuple[Notice, ...]:
    """Read fresh unsent intents, not a send lease or delivery guarantee."""
    now = _utc(now)
    result = []
    for owner, source, performance, revision, stamp, body in store.db.execute(
            """SELECT o.owner,o.source,o.performance,o.revision,o.stamp,o.body
               FROM outbox o JOIN events e USING(source,performance)
               WHERE o.status='pending' AND e.status='AVAILABLE' AND e.stamp=o.stamp
               ORDER BY o.owner,o.source,o.performance"""):
        data = json.loads(body)
        if (timedelta(0) <= now-datetime.fromisoformat(stamp) <= MAX_AGE
                and datetime.fromisoformat(data["starts_at"]) > now):
            result.append(Notice(owner, source, performance, revision, data))
    return tuple(result)


def acknowledge(store, notice: Notice, now: datetime) -> bool:
    """Offline acknowledgement simulation, guarded against superseded revisions."""
    with store.transaction():
        if notice not in pending(store, now):
            return False
        cursor = store.db.execute("""UPDATE outbox SET status='acknowledged',body=NULL
                                     WHERE owner=? AND source=? AND performance=?
                                       AND revision=? AND status='pending'""",
                                  (notice.owner, notice.source, notice.performance, notice.revision))
        return cursor.rowcount == 1
