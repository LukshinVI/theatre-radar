# Telegram-only HTTPS transport

Issue #6 (partial). This transport supports the fixed official Telegram Bot API
origin, only getUpdates, sendMessage and answerCallbackQuery, and a single
configured private recipient. It uses standard-library verified TLS, POST JSON,
no redirects or automatic retry, bounded request/response sizes, strict
response framing, and an isolated subprocess with a 20-second parent deadline.
The worker uses a 15-second socket timeout and accepts long-poll timeout up to
10 seconds. Proxy settings are rejected rather than silently bypassed.

The token is supplied through a private stdin pipe, not argv, and worker
stderr is discarded. Errors are sanitized. The token must still be protected
in the parent process, config file and OS account; subprocess isolation is not
a secret-store or full security sandbox. No token, owner ID, real response or
runtime configuration belongs in Git.

No real connection has been attempted. Unit tests use fake connections and
subprocesses. Before enabling the demo, implement durable runner cursor,
Telegram-wide cooldown and single-process ownership, measure the process
overhead, and verify secret loading/host isolation and explicit deployment
authorization. The existing provider hold stays in force; this transport
cannot select any theatre API host. The short polling default remains only
for offline tests; the future runner should use positive long polling as
recommended by the [official Bot API](https://core.telegram.org/bots/api#getupdates).

See [demo runner state](demo-runner.md) for the later persistent checkpoint and cooldown layer. Exclusive process ownership and a real launcher remain open.
