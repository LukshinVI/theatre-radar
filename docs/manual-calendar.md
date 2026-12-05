# Private manual sales calendar

Issue #26. SQLite v7 stores owner-scoped, manually entered sale-opening dates
separately from inventory, catalog snapshots, and the ticket outbox.

From the Russian main menu choose Calendar of sales, Add sale opening, and
a configured target. Enter an explicit date and time in Moscow time
(DD.MM.YYYY HH:MM, UTC+03:00), a short sales period or description, and
optionally an official theatre page reference. Confirm before saving. Existing
records can be corrected or deleted through revision-checked buttons.
The list is paginated, sorted by opening time, including elapsed records.
Elapsed dates are labeled as such, not as confirmation that sales began.

The same single allowed owner can maintain and view the calendar. No separate
administrator identity, bulk announcement parser, reminder scheduling, or
automated repertoire import is included yet. A record is a manually supplied
statement, not independent verification of its date, coverage or provenance.
References are restricted to exact official theatre HTTPS hosts with no
query or fragment; they are never fetched. Theatre name and date remain
editable through local configuration and manual record correction respectively.
The calendar has a local bound of 200 records per owner and rejects duplicate
target/time/period records. New or corrected opening dates must be in the
next two years. No source requests or real inventory notifications.

See [sales reminders](sales-reminders.md) for the later opt-in reminder scheduling. No inventory access is enabled.
