# Private invitation policy

Issue #44, part of #39. Offline SQLite v11 enrollment policy binds the
configured bot and administrator to exactly one recipient slot. The admin
can issue or rotate an invitation (128 random bits, valid for 30 minutes);
only its SHA-256 digest and expiry are stored. Redemption requires a trusted
private Telegram projection containing /join followed by the exact code.
The administrator cannot redeem the code. A successful redemption atomically
consumes the invitation. Revocation or invitation cancellation is
administrator-only and revision-checked. A revoked recipient's existing
session is erased and pending reminder rows disabled. Existing private
subscription and activity history is retained; a replacement recipient
must not see it. A stable administrator calendar namespace is reserved
for future integration.

The code is a bearer secret; share it privately with the intended recipient.
This module is not exposed to the network. The existing runner refuses a
database initialized for this policy, and the policy refuses a database
with an existing legacy runtime. Future integration must authenticate
redemption, check current enrollment at every action and send, separate
shared calendar from recipient reminder state, preserve a common cooldown
and implement admin menus. No claims of live revocation or delivery
suppression yet. No real API requests or host changes.
