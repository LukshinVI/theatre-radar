# Isolated synthetic ticket-return demonstration

Issue #32. The main Telegram menu offers a clearly marked Demonstration
screen. The scenario runs the existing subscription, inventory, layout,
matching, outbox and delivery-lease code against a fresh SQLite in-memory
database. No fixture is written to the user's database. A fictional
production, three invented seats and explicit synthetic prices are used.
The actual UI response is a requested demonstration, not a proactive
ticket notification. There is no purchase URL.

The scenario verifies sold-out, temporary source failure, two matching
adjacent seats returned under a per-ticket price cap, simulated delivery,
unchanged inventory suppression, and a second genuine synthetic return.
All checks use local simulated observations and delivery acceptance.
Any violated invariant fails the demonstration rather than displaying a
successful report. The output is repeatable and contains no live provider
claims. The tests exercise the real button handler and Telegram protocol
through injected synthetic replies and verify isolation from existing
subscriptions and persistent event/outbox state.

The private demo still requires actual Telegram acceptance, backup/restore,
operational recovery and approved deployment. Live ticket collection
remains blocked. No external API calls were performed.
