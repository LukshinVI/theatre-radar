# Contributing

Prefer small, reviewable changes with explicit behavior and failure modes.

Before opening a change, check the roadmap and architecture documentation. Keep refactoring and behavior changes separate when practical. Introduce dependencies only to solve a concrete problem.

## Engineering expectations

- Validate external data before updating durable state.
- Preserve the last known good inventory during source failures.
- Never assume an empty or malformed response means sold out.
- Distinguish inferred seat adjacency from confirmed adjacency.
- Keep provider-specific behavior inside adapters.
- Use synthetic fixtures; do not load-test external providers.
- All external provider requests remain on hold until endpoint-specific access is authorized. Never override the source access gate with a real network-backed test fixture.
- Keep runtime deterministic; avoid unnecessary dependencies and paid external APIs.
- Verify third-party licensing before incorporating code.
- Run relevant tests before publishing changes and report actual results with reproducible commands.
- Do not deploy before the readiness gates in the roadmap are met.

## Pull requests

Track each change in a GitHub issue, with acceptance criteria and links to the relevant PR. Use a feature branch; never publish unverified implementation commits directly to `main`. Before pushing, run `python -m unittest discover -v`, `python -m ruff check --select E9,F theatre_radar tests benchmarks deploy` and the branch coverage gate (90%). Run relevant synthetic capacity checks for performance-sensitive changes. Batch related changes before opening a PR. Merge only after all applicable PR checks pass for the exact head and current base. Failed checks must be investigated, not disabled. The active main ruleset requires pull requests, up-to-date branches, and the five GitHub Actions checks (quality, unit-tests on Python 3.10, 3.12 and 3.14, and capacity), without bypass actors. Capacity runs on every PR to main and every push to main, including documentation-only changes. Keep the required job names stable.


Include the problem, approach, trade-offs, reproducible tests, migration and rollback notes when applicable, and documentation updates. Follow Conventional Commits and Semantic Versioning once releases are published.

## Language

Use English for code identifiers, comments, tests, documentation, commit messages, issues and pull requests. Preserve source-language data and localize product-facing messages separately.

## Security

Read [SECURITY.md](SECURITY.md). Never commit production credentials, private configuration, or user data.
