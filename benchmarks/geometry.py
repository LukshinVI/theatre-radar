"""Offline geometry microbenchmark. Run from the repository root."""
import resource
import statistics
import sys
import time

from theatre_radar.geometry import Layout, Position, build_graph


def main():
    print(sys.version)
    print('seats,build_cpu_median_ms,pair_scan_cpu_median_ms,process_peak_rss_native')
    for n in (500, 1500, 5000):
        seats = tuple(Position(str(i), 's', str(i//50), i%50,
                               10*(i%50), 10*(i//50)) for i in range(n))
        layout = Layout(('mock', 'p', '1'), seats, True, True, 10)
        build, lookup = [], []
        for _ in range(50):
            t = time.process_time_ns()
            graph = build_graph(layout)
            build.append((time.process_time_ns()-t)/1e6)
            t = time.process_time_ns()
            graph.available_pairs(layout.key, graph.ids, confirmed_only=False)
            lookup.append((time.process_time_ns()-t)/1e6)
        print(n, round(statistics.median(build), 3),
              round(statistics.median(lookup), 3),
              resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, sep=',')


if __name__ == '__main__':
    main()
