"""Synthetic loopback capacity experiment; not a production load test."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import resource
import sys
import time

from tests.loopback_fixture import serve
from theatre_radar.catalog import Performance, Production, Subscription, monitoring_plan
from theatre_radar.geometry import Layout, Position, build_graph
from theatre_radar.inventory import State, Status
from theatre_radar.loopback import fetch
from theatre_radar.matching import TicketFilter, find_options


def run(n, subscribers, seats):
    now = datetime.now(timezone.utc)
    productions = tuple(Production(f"p{i}", "theatre", f"w{i}", "Synthetic")
                        for i in range(n))
    performances = tuple(Performance("mock", str(i), p.id, now + timedelta(days=1))
                         for i, p in enumerate(productions))
    subscriptions = tuple(Subscription(str(i), production_id=f"p{i % n}")
                          for i in range(subscribers))
    # Every performance is selected; profile must include at least n subscriptions.
    t = time.thread_time()
    plan = monitoring_plan(productions, performances, subscriptions, now)
    plan_cpu = time.thread_time() - t
    assert len(plan) == n
    positions = tuple(Position(str(i), "stalls", str(i//50), i%50,
                               10*(i%50), 10*(i//50)) for i in range(seats))
    seat_data = [{"id": str(i), "status": "free" if i % 10 in (0, 1) else "sold",
                  "price_kopecks": 100000} for i in range(seats)]
    bodies = {}
    # Pre-encode one template and substitute only the synthetic performance ID.
    template = {"source": "mock", "performance_id": "PERFORMANCE_ID",
                "observed_at": now.isoformat(), "seats": seat_data, "complete": True,
                "locks_complete": True, "empty_means_sold_out": True,
                "layout_revision": "v1"}
    raw = json.dumps(template, separators=(",", ":")).encode()
    total_bytes = 0
    calls = 0

    def respond(key):
        nonlocal total_bytes, calls
        body = raw.replace(b'"PERFORMANCE_ID"', json.dumps(key[1]).encode(), 1)
        total_bytes += len(body)
        calls += 1
        return 200, body, {"Content-Type": "application/json"}

    # Geometry is cached for the measured cycle. Include its build cost separately.
    t = time.thread_time()
    graphs = {key: build_graph(Layout((*key, "v1"), positions, True, True, 10))
              for key in plan}
    geometry_cpu = time.thread_time() - t
    states = {key: State(*key) for key in plan}
    filters = TicketFilter(2, 100000, "inferred")
    matched = 0
    with serve(respond) as port:
        t = time.thread_time()
        wall = time.monotonic()
        for key, subs in plan.items():
            observation = fetch(port, key, datetime.now(timezone.utc))
            check_at = datetime.now(timezone.utc)
            states[key].apply(observation.snapshot, check_at)
            assert states[key].health == Status.AVAILABLE
            options = find_options(observation, key, filters, check_at, graph=graphs[key])
            assert options.groups
            # One shared filter result per performance for this uniform-filter profile.
            matched += len(subs)
        wall = time.monotonic() - wall
        cycle_cpu = time.thread_time() - t
    assert calls == n and matched == subscribers
    return {"performances": n, "subscriptions": subscribers, "seats_per_performance": seats,
            "checks": calls, "matched_subscriptions": matched,
            "catalog_cpu_s": round(plan_cpu, 6), "geometry_cpu_s": round(geometry_cpu, 6),
            "cycle_client_cpu_s": round(cycle_cpu, 6), "cycle_wall_s": round(wall, 6),
            "projected_cycle_cpu_m": round(cycle_cpu / 300 * 1000, 3),
            "response_body_bytes": total_bytes,
            "projected_body_gb_per_30d": round(total_bytes * 288 * 30 / 1e9, 3),
            "combined_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "python": sys.version.split()[0]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--performances", type=int, required=True)
    parser.add_argument("--subscriptions", type=int, required=True)
    parser.add_argument("--seats", type=int, default=500)
    args = parser.parse_args()
    if not 1 <= args.performances <= 1000 or not args.performances <= args.subscriptions <= 10000:
        parser.error("unsupported profile")
    if not 50 <= args.seats <= 1500:
        parser.error("unsupported seat count")
    print(json.dumps(run(args.performances, args.subscriptions, args.seats), sort_keys=True))


if __name__ == "__main__":
    main()
