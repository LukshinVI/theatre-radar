# Roadmap

## Research
- [x] Initialize repository and project documentation.
- [ ] Verify permitted source access and real inventory.
- [ ] Confirm source contracts, freshness and sold-out semantics.

## Prototype
- [x] Consolidate and import the inventory contract and in-memory state machine.
- [x] Import and harden one-shot connectivity diagnostics (mocked transport tests).
- [x] Add offline unit tests and CI configuration.
- [x] Verify first remote CI run.
- [x] Implement and test seat-pair adjacency on synthetic layouts.
- [ ] Verify provider geometry semantics and bind live inventory to layout revisions.
- [ ] Build a local provider emulator.
- [ ] Implement catalog discovery and subscription filters.

## Readiness
- [ ] Measure resource consumption and test failure handling.
- [ ] Verify connectivity and resource headroom on the target host.
- [ ] Review feasibility, accuracy, access restrictions and costs before product development.

## Product
- [ ] Implement persistent state, notification delivery and operational controls.
- [ ] Verify recovery and deployment readiness.

Live inventory verification is a blocking gate for production. No deployment is authorized by this roadmap.
