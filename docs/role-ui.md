# Offline admin and recipient roles

Issue #40, part of deployment blocker #39. Exactly one distinct configured
administrator and one recipient. The role UI is not connected to the existing
single-owner launcher. The administrator manages the shared manual calendar
and reads current recipient subscriptions, recent structured activity, and
current reminder status counts. The administrator cannot subscribe or enable
recipient reminders. The recipient cannot edit calendar entries or inspect
administrative screens. All actions are checked against explicit role allowlists
as well as the existing owner-bound session and stale revision guards.

For the single-recipient demo the calendar and its reminder rows use the
recipient namespace; changes by the administrator invalidate obsolete schedules.
This is not a general multi-user calendar schema. Activity stores timestamps
and enumerated action codes only, up to 500 records per recipient. The user
menu discloses administrative visibility. No raw arbitrary message bodies,
token, drafts, or subscription values enter the activity log. Current saved
subscriptions remain readable by the administrator. The log records interactions
and committed selected actions, not full historical subscription contents,
error telemetry or historical delivery outcomes after an announcement is removed.

SQLite schema v9. Enrollment, revocation, durable role identity binding,
transport routing, delivery history, and actual Telegram acceptance remain open.
The old launcher remains single-owner and must not be used for the two-role
deployment. No provider traffic or VPS changes.
