"""Offline broad-selector and heterogeneous-filter capacity experiment."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import resource
import time

from theatre_radar.catalog import Performance, Production, Subscription, monitoring_plan
from theatre_radar.geometry import Layout, Position, build_graph
from theatre_radar.inventory import Observation, Seat, Snapshot
from theatre_radar.matching import TicketFilter, find_options


def run(n, subscribers):
    now = datetime.now(timezone.utc)
    productions = tuple(Production(str(i), str(i % 10), str(i), "Synthetic",
                                   genre="drama", city="city") for i in range(n))
    performances = tuple(Performance("mock", p.id, p.id, now + timedelta(days=1))
                         for p in productions)
    subscriptions = tuple(Subscription(str(i), city="city") if i % 10 == 0
                          else Subscription(str(i), theatre_id=str(i % 10))
                          if i % 10 == 1 else Subscription(str(i), production_id=str(i % n))
                          for i in range(subscribers))
    filters = {str(i): TicketFilter(2 if i % 3 else 1, 100000 + (i % 7) * 10000,
                                    "inferred" if i % 3 else "any",
                                    frozenset({"stalls"}) if i % 2 else None)
               for i in range(subscribers)}
    start = time.process_time()
    plan = monitoring_plan(productions, performances, subscriptions, now)
    plan_cpu = time.process_time() - start
    positions = tuple(Position(str(i), "stalls", str(i//50), i%50,
                               10*(i%50), 10*(i//50)) for i in range(500))
    seats = tuple(Seat(str(i), "free" if i % 10 < 2 else "sold", 100000 + i%7*10000)
                  for i in range(500))
    evaluations = matches = fanout = 0
    start = time.process_time()
    for key, ids in plan.items():
        graph = build_graph(Layout((*key, "v1"), positions, True, True, 10))
        observation = Observation(Snapshot(*key, now, seats, True, True, True), "v1")
        cache = {}
        for sid in ids:
            filt = filters[sid]
            if filt not in cache:
                cache[filt] = find_options(observation, key, filt, now, graph=graph)
                evaluations += 1
            matches += bool(cache[filt].groups)
            fanout += 1
    cpu = time.process_time() - start
    assert fanout == sum(map(len, plan.values()))
    assert matches > 0
    return {"performances": n, "subscriptions": subscribers, "planned": len(plan),
            "fanout": fanout, "unique_filter_evaluations": evaluations, "matches": matches,
            "catalog_cpu_s": round(plan_cpu, 6), "filter_and_geometry_cpu_s": round(cpu, 6),
            "projected_cpu_m": round((cpu + plan_cpu) / 300 * 1000, 3),
            "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--performances", type=int, required=True)
    parser.add_argument("--subscriptions", type=int, required=True)
    args = parser.parse_args()
    if not 1 <= args.performances <= 1000 or not 1 <= args.subscriptions <= 10000:
        parser.error("unsupported profile")
    print(json.dumps(run(args.performances, args.subscriptions), sort_keys=True))
