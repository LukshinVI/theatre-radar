# Integrated enrolled private runtime

Issue #46, part of #39. The administrator can create or rotate a
30-minute invitation from the access menu, cancel it, and confirm
revocation. The user redeems a code in a private message; the code is
not copied to a draft or an activity event. A successful redemption
and the incoming update checkpoint commit together. The code is a
bearer secret and must be shared privately. No automatic reply to
unknown senders without a valid code.

The administrator owns one stable common calendar independently of
enrollment. Schema v12 separates calendar ownership from reminder
recipient ownership and migrates legacy rows without changing their
identity. Calendar edits invalidate outdated preferences for every
recipient. Revocation disables pending reminders, marks in-flight
reminders uncertain and erases sessions; a replacement recipient
must opt in independently and cannot inspect a prior recipient's
subscriptions or activity. Existing private history is retained.

The enrolled runtime shares the existing conservative request boundary
and persists one cursor/cooldown across role changes. The transport and
runner both check the current membership before sending. The single
exclusive runner assumption is required; external database mutation
during operation is unsupported. A previously accepted Telegram
message cannot be recalled by revocation. No actual provider or
Telegram requests were performed. The deployment launcher and durable
historical delivery outcomes remain outstanding; do not activate the
legacy launcher for the two-role service.