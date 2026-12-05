# Heterogeneous and repeated-cycle experiments

Measured in [GitHub Actions run 47503333691](https://github.com/LukshinVI/theatre-radar/actions/runs/47503333691), commit 61854238c3049a2db0433ac916d7d396a2e3e721. Synthetic data only.

| Performances | Subscriptions | Fan-out | Unique filter evaluations | Catalog CPU s | Filter + geometry CPU s | Peak RSS KiB |
|---:|---:|---:|---:|---:|---:|---:|
| 20 | 100 | 300 | 255 | 0.000420 | 0.048721 | 15440 |
| 100 | 1000 | 11800 | 1900 | 0.011084 | 0.329587 | 16932 |
| 500 | 10000 | 558000 | 10434 | 0.478144 | 2.232310 | 47440 |

Cache reuse occurs only in the benchmark, per performance and identical filter. No network, persistence, delivery, or distinct-filter worst-case guarantee is included.

The accelerated experiment processed 2000 cycles x 100 states = 200000 observations, with 40100 events and no assertion failures, in 3.994 seconds. Traced Python allocations after GC: 39372, 41116 and 42928 bytes at cycles 201, 1001 and 2000. RSS high-water remained 15296 KiB. This is not a real-time soak test and does not establish absence of leaks. The state machine alone was exercised; a sustained integrated experiment remains open.

Reproduce with `python -m benchmarks.heterogeneous --performances 500 --subscriptions 10000` and `python -m benchmarks.soak --cycles 2000 --performances 100`.
