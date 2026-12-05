# Two-role durable Telegram routing

Issue #42, part of #39. The single polling cursor and shared Telegram
cooldown are reused. The trusted protocol projects updates against exactly
the two configured private identities and routes the resulting panel only
to its actor. The default send target in the role runner is the recipient,
so due calendar reminders never target the administrator. The fixed
RoleTransport delegates to two existing single-owner HTTPS transports with
the same token; it does not accept a third destination.

Schema v10 binds the distinct admin to the existing runtime bot/recipient
identity. A legacy single-owner runtime cannot silently become a role
runtime, nor can a role runtime be opened by the legacy runner. Changing
identity requires explicit future enrollment/revocation design. For this
increment use a fresh database and fixed trusted identities. All checks
are synthetic. No launcher activation, token enrollment, revocation,
historical delivery journal or real API calls. Deployment remains blocked
by #39.