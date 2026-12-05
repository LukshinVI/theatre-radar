"""Accelerated repeated-cycle experiment, not a real-time endurance certification."""
import argparse
from datetime import datetime, timedelta, timezone
import gc
import json
import resource
import time
import tracemalloc

from theatre_radar.inventory import Seat, Snapshot, State, Status


def run(cycles, count):
    now = datetime.now(timezone.utc)
    states = [State("mock", str(i)) for i in range(count)]
    seats = (Seat("a", "free", 100), Seat("b", "sold", 100))
    samples = []
    events = 0
    tracemalloc.start()
    start = time.monotonic()
    for cycle in range(cycles):
        stamp = now + timedelta(seconds=300*cycle)
        phase = cycle % 5
        for state in states:
            snapshot = Snapshot(state.source, state.performance_id, stamp,
                                () if phase == 3 else seats, True, True, True,
                                Status.ERROR if phase == 1 else None)
            emitted = state.apply(snapshot, stamp)
            assert bool(emitted) == (cycle == 0 or phase == 4)
            assert state.current(stamp).status == (
                Status.ERROR if phase == 1 else Status.SOLD_OUT if phase == 3
                else Status.AVAILABLE)
            events += len(emitted)
        if cycle in {cycles//10, cycles//2, cycles-1}:
            gc.collect()
            current, peak = tracemalloc.get_traced_memory()
            samples.append({"cycle": cycle+1, "traced_current_bytes": current,
                            "traced_peak_bytes": peak,
                            "rss_high_water_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
    tracemalloc.stop()
    return {"cycles": cycles, "performances": count, "observations": cycles*count,
            "events": events, "wall_s": round(time.monotonic()-start, 3),
            "samples": samples}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cycles", type=int, default=1000)
    parser.add_argument("--performances", type=int, default=100)
    args = parser.parse_args()
    if not 10 <= args.cycles <= 10000 or not 1 <= args.performances <= 1000:
        parser.error("unsupported profile")
    print(json.dumps(run(args.cycles, args.performances), sort_keys=True))
