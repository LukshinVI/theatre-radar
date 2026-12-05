# Geometry microbenchmark

Run offline from the repository root on Linux:

```bash
python -m benchmarks.geometry
```

Initial local experiment (2026-12-05, Python 3.13.5, 50 repetitions per size, synthetic straight rows of 50 seats, all seats free):

| Seats | Build median CPU ms | Pair scan median CPU ms | Process high-water RSS KiB |
|---:|---:|---:|---:|
| 500 | 0.665 | 0.031 | 95772 |
| 1500 | 2.031 | 0.098 | 96412 |
| 5000 | 7.138 | 0.358 | 98716 |

The table was measured using an equivalent inline benchmark before publication of the standalone script. CPU time excludes fixture creation and does not include I/O, parsing or provider requests. RSS is cumulative process high-water memory in the local execution environment, not incremental graph allocation or a VPS memory requirement. Results are not end-to-end capacity estimates. No external traffic or model calls were generated.

The local offline unit suite passed 29 test methods in 0.077 seconds, including parameterized subtests. The published implementation and test blob hashes were checked against the locally executed files.

## Capacity experiment

See [loopback capacity results](capacity-results.md) for measured CPU, memory, payload traffic projections and catalog indexing results.

## Heterogeneous and repeated-cycle experiments

See [endurance results](endurance-results.md) for broad catalog selectors, filter fan-out and accelerated state cycles. They are not integrated real-time soak tests.
