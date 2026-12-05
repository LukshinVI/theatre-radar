# Target host preflight

Use an unprivileged shell and a separate temporary checkout. No sudo, systemd units, cron jobs, package installation, database migrations, or changes to existing applications are required. The commands below are instructions only; no target host has been accessed.

From a checkout of this repository, first run the offline checks:

```bash
python3 -m unittest discover -v
python3 -m theatre_radar.preflight
```

The host report contains only visible CPU count, load average, memory totals, free disk space and Python version. It does not report hostname, IP address, paths, usernames, process list or environment variables. Host-level readings may not reflect cgroup constraints; verify applicable quotas and headroom separately.

Only after verifying source access rules, execute a single approved source probe with an outer wall-clock limit:

```bash
timeout --kill-after=2s 20s python3 -m theatre_radar.diagnostics --live --source lenkom
```

A successful HTTP result is transport evidence only. Stop on access restrictions, rate limits or redirects; do not repeat automatically. The widget example is a dated research lead, not a stable endpoint. Do not use a probe result to claim availability.

Review reports privately. Do not publish host resource reports or raw network responses to the public repository. No deployment until a source passes live inventory verification and the host has measured resource headroom.

Before any target-host probe, review the [security and isolation gate](security-preflight-review.md) and review [source access evidence](source-access-review.md). Published geographic measurements do not certify the target. An application challenge, access denial or PROXY_CONFIGURED result is a stop condition; no changes to VPN routing or TLS trust are part of preflight.
