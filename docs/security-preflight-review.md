# Security and isolation review — 2026-12-05

Scope: repository prototype, diagnostic entry point, synthetic HTTP and JSON boundaries, and proposed deployment isolation. This is a self-review, not an external penetration test or a target-host assessment.

## Findings

| Risk | Status |
|---|---|
| Ambient HTTP proxy may route a diagnostic unexpectedly and expose proxy credentials | Default diagnostic now stops before network access if proxy configuration is detected; direct handler is explicit when none is configured. No routing changes. |
| Oversized or malicious synthetic inventory | Existing 2 MB body limit and strict schema; add 10,000-seat and 256-character printable identifier limits, nested JSON rejection regression. These are synthetic defensive bounds, not verified provider limits. |
| Network denial, redirect or challenge | No automatic retry or redirect; challenge detection for real adapters remains open. A diagnostic HTTP 200 is not verified inventory. |
| Slow response / DNS stall | Socket timeout is not a wall deadline; only approved one-shot commands with an outer kill deadline. Live worker cancellation and reaping remain unimplemented. |
| SSRF / malicious purchase link | Existing diagnostic URLs fixed and loopback bound to 127.0.0.1. Future adapter must validate destination and redirect policy, reject private destinations and user-supplied URLs, and validate display links. Not implemented for real sources. |
| Resource contention with co-hosted applications | No service is deployed. Require a dedicated unprivileged account, separate working/state directory, CPU/memory/task limits, bounded storage/log retention and measured headroom before deployment. |
| User data disclosure or cross-user subscription access | No Telegram or persistence layer exists. Require owner-scoped operations and tests for forged callbacks, stale revisions and unauthorized reads/writes. Do not log chat identifiers or tokens publicly. |
| Restart bypass of rate-limit holds | In-memory admission only; durable cooldown and operator hold recovery required before live scheduling. |

## Isolation design (proposed, not applied)

Use a dedicated non-root service account with no access to other application directories, no sudo, no shared databases or secrets, no inbound listening socket in HTTP-only operation and no changes to routing, firewall or existing service configuration. Restrict writable paths to dedicated state/log locations; use a read-only application tree, restrictive file creation permissions and explicit outbound allowlist design after provider validation. Verify systemd sandbox and cgroup controls on the actual host before enabling a unit. Initial resource targets remain 50 millicores average, 500 millicores peak quota, 256 MiB memory and 1 GiB storage budget; these are provisional limits, not measurements. Check ancestor cgroup limits and disk quota/retention separately. Abort if isolation cannot be guaranteed or if existing services show degradation. No privileged setup is part of research preflight.

## Gate 3.10

- **GO:** offline tests and development-only experiments, documentation, and read-only resource inspection in an unprivileged temporary checkout when target access is explicitly arranged.
- **Conditional GO:** single approved connectivity diagnostic with an outer deadline, only after source access scope is confirmed. No automatic polling and no inventory claim from a diagnostic.
- **NO-GO:** production deployment, scheduled provider collection, real notification delivery or any claim of seat availability. No verified live seat source, permission, actual geographic measurement, host isolation/headroom, persistent recovery or integrated soak.

A green CI run does not override these gates. If no permissible seat source exists, stop and reassess rather than silently ship a catalog-only substitute.
