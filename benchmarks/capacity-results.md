# Synthetic loopback capacity

Measured on GitHub Actions Ubuntu runners, Python 3.12.16, 2026-12-05. Each profile is a separate process and one sequential inventory cycle. The server binds to loopback; no external provider is contacted.

Source: [baseline run](https://github.com/LukshinVI/theatre-radar/actions/runs/47500648037), [indexed run](https://github.com/LukshinVI/theatre-radar/actions/runs/47500713556), [53-test CI run](https://github.com/LukshinVI/theatre-radar/actions/runs/47500713635).

## Indexed implementation

| Performances | Subscriptions | Seats/show | Catalog CPU s | Geometry CPU s | Cycle client CPU s | Cycle wall s | Projected cycle CPU m | Combined peak RSS KiB | Projected body GB/30d |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 20 | 20 | 500 | 0.000100 | 0.016127 | 0.021593 | 0.023756 | 0.072 | 24696 | 4.506 |
| 100 | 100 | 500 | 0.000458 | 0.093026 | 0.109983 | 0.120695 | 0.367 | 33788 | 22.530 |
| 500 | 1000 | 500 | 0.002684 | 0.432858 | 0.504310 | 0.545194 | 1.681 | 79160 | 112.656 |
| 1000 | 10000 | 500 | 0.016033 | 0.938914 | 1.031639 | 1.111249 | 3.439 | 138228 | 225.313 |
| 20 | 20 | 1500 | 0.000094 | 0.046627 | 0.059656 | 0.061955 | 0.199 | 30784 | 13.578 |

CPU projection = client thread CPU seconds per cycle / 300 seconds * 1000. Body traffic projection = response bytes per cycle * 288 cycles/day * 30 days / 1e9. These are arithmetic extrapolations, not measured continuous usage. Catalog and geometry construction CPU are measured separately and excluded from cycle CPU. The memory measurement includes both client and fixture server in the same process, cached graphs and all state.

## Catalog optimization

For the 1000-performance / 10000-subscription profile, catalog matching took 5.857791 CPU seconds before indexing and 0.016033 seconds afterwards (about 365x in these individual runs). Subscriptions in this profile target distinct production IDs, with ten subscriptions per production. This is a favorable workload for the index, not a universal speedup; broad theatre or city subscriptions can still produce large candidate sets. A reference-equivalence regression test covers all supported selectors and compound matching.

## Limitations

The workload uses one common ticket filter, 20% free seats, cached complete geometry and one synthetic JSON response per performance. No TLS, WAN latency, provider throttling, separate lock requests, database I/O, Telegram delivery, retries, or heterogeneous per-user filter fan-out is included. Each profile is a single run, not a statistical distribution. Resource targets are not yet certified for a production deployment. No soak test has been performed.

## Reproduce

```bash
python -m benchmarks.capacity --performances 20 --subscriptions 20 --seats 500
python -m benchmarks.capacity --performances 100 --subscriptions 100 --seats 500
python -m benchmarks.capacity --performances 500 --subscriptions 1000 --seats 500
python -m benchmarks.capacity --performances 1000 --subscriptions 10000 --seats 500
python -m benchmarks.capacity --performances 20 --subscriptions 20 --seats 1500
```

Run on Linux from the repository root. Tests and capacity experiments must never target live ticket services.
