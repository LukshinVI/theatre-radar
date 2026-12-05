# Private demo runner state

Issue #22. Schema v6 binds the local runtime to one configured numeric bot
identity and one private recipient. The runner composes existing Telegram
protocol handling and durable subscription UI. Each step performs one bounded
long-poll batch, without sleep or hidden retries. Update checkpoint and local
mutation commit together before outbound UI responses; a lost UI response is
not retried automatically.

The [Bot API](https://core.telegram.org/bots/api#getupdates) confirms an update
when a higher offset is supplied. After a successful empty batch the confirmed
offset is cleared. Offsets older than one day (or ahead of local time) are
discarded before polling because update numbering can change after a week of
inactivity. The existing bounded exact update-ID ledger still rejects replays.
Telegram does not retain unreceived updates indefinitely.

Every Telegram call records an in-flight marker before invoking the transport.
A valid 429 persists its full retry interval for all methods; delays exceeding
one day are held indefinitely rather than shortened. Malformed 429 and
authentication/conflict responses hold the runner. Other transport or protocol
errors get a conservative 60-second cooldown. A process crash leaving an
in-flight marker requires explicit operator review; this is deliberately
fail-closed. No administrative reset CLI is included yet. A network timeout
cannot prove that a UI message was not accepted.

This is a single-step library with synthetic tests, not a deployed service.
The future launcher must provide an exclusive OS process lock for the database
and dedicated bot, a secret configuration, monotonic scheduling, graceful
shutdown, and reviewed administrative recovery. No provider polling, real
inventory notification, Telegram token or live call is enabled. Calendar and
demo content remain separate work.

See [private demo launcher](demo-service.md) for the later exclusive local state lock, configuration and paced loop. Actual deployment and administrative recovery remain open.
