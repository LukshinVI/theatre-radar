# Product acceptance scenarios

Target behavior for a future Telegram interface. Not a deployed feature list.

1. Create a subscription by work, production, theatre, genre or credited person/role; combine selectors using AND. Independently set per-ticket price, quantity, date window, weekday and adjacency preference. Strict adjacency requires verified evidence; preferred adjacency may offer clearly labeled nonadjacent alternatives, which is not yet implemented.
2. Maintain independent subscriptions. A broad director subscription capped at 8,000 RUB per ticket and a specific production capped at 15,000 RUB per ticket must not mutate each other. A specific subscription can admit a performance rejected by a broader subscription. For overlapping subscriptions, deliver one notification for the same recipient and inventory event, identifying the matching subscriptions; an explicit suppress/override rule is a separate future feature, not implied by independent subscriptions.
3. Edit, pause, resume or delete a subscription at any time. Changes must be owner-scoped, persisted, atomic, versioned and invalidate stale pending notifications. An edit that makes existing fresh inventory eligible must be evaluated without waiting for seat IDs to change. Decide replay behavior explicitly; never present stale inventory as current.
4. Discover a new performance that matches an existing broad subscription. Deduplicate monitoring by source/performance and do not infer availability from catalog links.
5. Notify only when validated inventory satisfies the current subscription; show theatre, performance, time, price semantics, seat details, adjacency evidence, observation timestamp and validated purchase URL. A ticket may be sold before checkout; no purchase, hold or guarantee by the bot.
6. Isolate multiple users, avoid duplicate delivery across overlapping subscriptions, prevent forged or stale callback actions, and handle restarts/outbox retries without claiming exactly-once Telegram delivery.

The initial offline catalog acceptance scenario exercises independent filter changes, pausing and discovery of a new matching performance using the catalog/filter functions.

Offline SQLite CRUD and transactional reconciliation now exercise persisted owner-scoped edits, price changes, pause/resume, overlapping subscriptions, known sold-out/return transitions and recovery from source failures. No live provider promotion, authenticated callbacks, Telegram send/receipt, or preferred-adjacency fallback has been enabled. See [event state](event-state.md) for the explicit initial coalescing and replay policy.
