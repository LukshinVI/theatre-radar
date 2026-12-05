# Enrolled demo service and delivery journal

Issues #48 and #49, part of #39. The systemd template now uses
theatre_radar.role_service. Its configuration accepts exactly admin,
token and targets, with the same restrictive ownership/permissions as
the legacy launcher. There is no configured recipient; enrollment
happens only through the administrator's private access menu. The
legacy owner-key configuration is deliberately rejected by this launcher.
Use a fresh dedicated state database; an existing legacy runtime
requires explicit migration, not automatic conversion.

The offline --check initializes local enrolled state and verifies binding
without network calls. --run-telegram-demo explicitly enables only the
fixed-origin Telegram transport. State locking, sanitized errors and
service limits remain unchanged. No source collection is authorized.

Schema v13 records reminder-attempt metadata in a global bounded journal
(last 1,000 attempts). Claim and initial uncertain journal entry commit
before transport; completion and final outcome commit together. On restart
interrupted sending rows are marked uncertain, and persisted runtime holds
are respected. History is independent of the calendar and survives
calendar edits/deletion. The administrator sees only the currently
enrolled recipient's last ten attempts; replacement recipients cannot
inherit or inspect past private history. Outcomes reflect Telegram
acceptance, explicit rejection, rate limiting, or uncertainty, not reading.
No raw message text, token or response is recorded.

Run the suite under the dedicated unprivileged systemd preflight before
starting; host unit validation and actual Telegram acceptance remain #38.
The integrated enrolled tests use a synthetic transport. The existing
accelerated capacity profile still exercises legacy UI, not a sustained
live enrolled-service workload. No host configuration or live requests
were made in this change.
