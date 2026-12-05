# Private Telegram protocol adapter (offline)

Issue #6, partial. Implements request construction for getUpdates, sendMessage
and answerCallbackQuery, private-owner update projection, ordered bounded batch
validation, inline keyboard encoding, and conservative send result parsing.
Reference: [official Bot API](https://core.telegram.org/bots/api), including
Update, CallbackQuery, getUpdates, sendMessage and ResponseParameters.

The injected transport is a trusted dependency; this is not a webhook listener
or a complete authenticated HTTPS client. No live token, real network call,
runner, durable cursor, persistent Telegram-wide cooldown or deployment is
included. Tests use synthetic JSON responses. A later real transport must use
the fixed HTTPS Bot API origin, verify TLS, reject redirects, bound deadlines and
responses, and redact tokens and raw updates from logs. It must serialize
polling/sends and honor persistent cooldowns before further calls. No live
ticket provider access is needed for this UI.

Only a private message or accessible private-chat callback from the configured
human owner is projected. Button callback data is opaque and checked against
the persistent screen. Duplicate mutations are rejected by the existing ledger.
Polling advances a returned cursor only through locally processed/skipped
updates; the runner must persist it and respect Telegram's offset semantics.
A lost screen response is not replayed automatically; /start restores navigation.
No claim of exactly-once UI delivery. A send timeout or malformed response is
uncertain, not proof of failure; explicit valid 429 reports the retry interval.

A separate [Telegram-only HTTPS client](telegram-https.md) is available for future explicit construction. It has not been connected to a running bot; the persistent runner remains open.
