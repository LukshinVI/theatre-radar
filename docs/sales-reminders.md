# Manual sale-opening reminders

Issue #28. SQLite schema v8. The calendar owner may explicitly enable two
reminders (24 hours and 15 minutes before the manually entered opening) from
an announcement's detail screen. No default opt-in, subscription inference,
provider inventory check or ticket claim. The text always states manual
provenance and that availability has not been checked.

The first delivery window ends 15 minutes before the opening; the second
ends at the opening. If the service was unavailable, an expired window is
not replayed. At most one due reminder is attempted per runner step, after
processing the current inbound batch so a cancellation or correction can
take effect. The shared Telegram transport cooldown is respected. Valid 429
responses may retry within the original window (at most five attempts);
other ambiguous sends are terminal. An interrupted sending marker becomes
uncertain on the next eligible claim. No automatic replay of uncertainty.

Disabling suppresses pending reminders; re-enabling does not reset sent or
uncertain outcomes. A correction invalidates the prior schedule and requires
renewed opt-in. Deletion cascades to associated reminder state. The exclusive
demo launcher is required; this is not a distributed queue. A transport
acceptance may still race with an external edit or process interruption;
exactly-once delivery is not claimed. Only synthetic transports have been
tested. No provider requests, real Telegram sends or VPS changes.

A metadata-only correction at the same opening time retains terminal outcomes
and the attempt budget; pending slots are disabled until renewed opt-in.
