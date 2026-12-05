# Durable offline delivery lifecycle

Issue #7, partial. SQLite schema v5 records per-owner/per-event delivery claims,
attempts and uncertain outcomes independently of the changing outbox revision.
One active attempt per recipient is allowed. No Telegram API, real network
transport, token, or outbound notification is enabled.

A claim is not a send. Immediately before a hypothetical send, begin() checks
the lease token, exact current outbox revision, freshness and recipient cooldown.
It commits the sending boundary before returning the current notice. Expired
claims are safely reclaimable; an expired sending lease becomes uncertain and
is never retried automatically. A transport must classify timeout, interrupted
response, or crash after possible acceptance as uncertain, not as safe retry.
A definite nonacceptance permits bounded exponential backoff; five attempts
exhaust the automatic budget. Explicit rate limits apply to all events for the
recipient and survive restarts. Extremely long delays hold the recipient
indefinitely pending an explicit future administrative recovery procedure.

A confirmed delivery acknowledges matching message identity (event, layout,
seat IDs/prices, title, theatre, start time, adjacency confidence) even if an
unchanged observation refreshed the revision while delivery was in progress.
Different message identity remains eligible. A confirmed delivery may acknowledge
the same suspended option during an outage to avoid a duplicate on recovery.
This conservative policy can coalesce a sold-out/return cycle that happens
during a single in-flight send; it does not promise every transient return.

Held or uncertain attempts require an explicit operator determination of
whether the previous message was delivered or retry is definitely safe.
Neither a crash nor lack of a receipt is proof of nonacceptance. The old
acknowledge() helper remains for offline tests only; never use it as a live
dispatcher. Freshness is checked at begin, but inventory can change immediately
after that boundary. Actual transport needs a bounded deadline shorter than
the lease and serialized execution; no database lock is held during a network
operation. Wall-clock discontinuities and retention/administrative tooling
remain operational work.

Remaining: real authenticated Telegram transport, safe error classification,
verified seat labels/links and price provenance, notification formatting,
operator reconciliation UX, bounded retention and sustained integrated
testing. No live source activation or deployment authorized.
