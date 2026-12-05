# Roadmap

Active implementation work is tracked in [GitHub Issues](https://github.com/LukshinVI/theatre-radar/issues). Use issue-linked pull requests and green checks before merging. Priorities and acceptance criteria are recorded in the issues.

## Research
- [x] Initialize repository and project documentation.
- [x] Record public source discovery and documented integration paths.
- [x] Observe and decode a real provider event-summary schema offline (sold-out and available cases).
- [x] Observe a flat real seat scheme and reconcile aggregate price-category counts; add offline research decoder.
- [x] Implement offline event-bound UBS capture replay and detect observed inventory/price changes.
- [x] Review published UBS access agreement and record a NO-GO for scheduled UI access.
- [x] Review published terms and documented access for candidate providers ([matrix](docs/provider-access-matrix.md), #14).
- [ ] Obtain permitted source access and verify production inventory semantics. All live collection remains disabled; no UBS inventory API requests pending clarification.
- [ ] Confirm source contracts, freshness and sold-out semantics.

## Prototype
- [x] Consolidate and import the inventory contract and in-memory state machine.
- [x] Import and harden one-shot connectivity diagnostics (mocked transport tests).
- [x] Add offline unit tests and CI configuration.
- [x] Verify first remote CI run.
- [x] Implement and test seat-pair adjacency on synthetic layouts.
- [ ] Verify provider geometry semantics and bind live inventory to layout revisions.
- [x] Build an in-process synthetic provider replay and wire decoder.
- [x] Exercise HTTP transport against a loopback provider emulator.
- [x] Implement normalized in-memory catalog matching and subscription filters (synthetic data).
- [x] Implement Maly/UBS request planning and event-ID discovery with injected offline transport.
- [x] Add offline durable verified catalog snapshots and event ownership checks.
- [ ] Verify and implement authorized live catalog discovery, date/city binding and permitted network transport.
- [ ] Verify actual fee-inclusive pricing and layout revision semantics.

## Preflight quality review (before target host access)
- [x] Review current prototype and record findings in [audit report](docs/audit/2026-12-05.md).
- [x] Verify audit fixes and establish coverage and static-check baseline.
- [x] Add targeted coverage-gap regressions and establish provisional 90% combined coverage floor.
- [ ] Reassess coverage gaps and invariant tests as new modules are added.
- [x] Profile heterogeneous subscription filters and broad catalog selectors (synthetic workload).
- [x] Run accelerated repeated state cycles and measure traced allocations.
- [ ] Run sustained integrated synthetic tests, including transport and persistent state.
- [x] Design and test offline polling admission, source-wide cooldown and mass-failure isolation.
- [ ] Bind admission to the real transport, persisted cooldowns and approved source quotas; verify restart and deadline behavior.
- [x] Recheck public source feasibility, documented partner routes and published geographic-access evidence.
- [ ] Verify endpoint-specific access permission and actual geographic reachability; review applicable partner terms before live requests.
- [x] Review prototype security boundaries and proposed isolation; record conditional preflight Go/No-Go.
- [ ] Verify actual target-host isolation, effective quotas and resource headroom.

## Readiness
- [x] Measure synthetic loopback capacity and baseline transport failure handling.
- [ ] Profile heterogeneous subscription filters, persistent state and sustained operation.
- [ ] Measure live provider resource consumption and end-to-end failure handling.
- [x] Prepare read-only target host preflight.
- [ ] Verify connectivity and resource headroom on the target host.
- [ ] Review feasibility, accuracy, access restrictions and costs before product development.

## Product
- [x] Enforce a fail-closed runtime hold for built-in real provider diagnostics (#16).
- [x] Implement offline persistent owner-scoped subscription CRUD with revision checks and pause/resume.
- [x] Implement offline transactional normalized event state, eligibility reconciliation and versioned notification intents.
- [x] Implement offline Russian-language subscription command handler with owner/revision guards.
- [x] Add an offline single-owner button workflow, persistent screens and replay rejection (#6, partial).
- [x] Add offline durable delivery claims, safe retries, recipient cooldowns and uncertainty handling (#7, partial).
- [x] Add offline Telegram Bot API protocol adapter and private-owner projection (#6, partial).
- [x] Implement fixed-origin bounded Telegram-only HTTPS transport with mocked tests (#6, partial).
- [x] Add durable single-step Telegram demo runner state, checkpoints and cooldowns (#22).
- [x] Add an explicit private Telegram demo launcher with local state lock and configuration (#24).
- [x] Add private manually maintained sales calendar with owner-scoped edits (#26).
- [x] Add opt-in manual sale-opening reminders (#28).
- [x] Expose optional date, weekday, city and sector subscription filters (#30).
- [x] Add an isolated synthetic ticket-return demonstration (#32).
- [x] Review private demo operational readiness and prepare an isolated service template (#34).
- [x] Add integrated offline private demo acceptance and accelerated disk-backed profile (#36).
- [x] Add offline separate admin/recipient UI and bounded structured activity (#40).
- [x] Add fixed two-role protocol routing and shared persistent runtime (#42).
- [x] Add offline single-recipient invitation and revocation policy (#44).
- [x] Integrate offline enrolled role runner and stable shared calendar (#46).
- [x] Add bounded reminder delivery history and enrolled demo launcher (#48, #49).
- [ ] Verify final enrolled demo acceptance and deployment (#39, #38).
- [ ] Verify target-host limits and actual Telegram-only smoke after explicit approval.
- [ ] Add verified operator recovery for the private demo.
- [ ] Integrate authenticated Telegram transport and user-facing notification delivery against [product acceptance scenarios](docs/product-acceptance.md).
- [ ] Integrate durable catalog with the planner and outbox; implement persisted polling state, retention and operational controls.
- [ ] Verify recovery and deployment readiness.

Automated backup infrastructure is deferred for the private demo; use a consistent local SQLite copy before migration. Production recovery acceptance remains open.

Live inventory verification is a blocking gate for production. No deployment is authorized by this roadmap.
