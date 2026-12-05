# Loopback transport verification

The HTTP fixture binds only to 127.0.0.1 and replays synthetic inventory. The client never connects to real providers, follows redirects or retries. It uses a socket timeout and a bounded response read; this is not an absolute end-to-end deadline. Non-JSON, compressed, oversized, malformed or length-mismatched responses cannot produce a trusted inventory. Failure statuses flow through the existing state machine.

Run `python -m unittest tests.test_loopback -v`. Live adapters remain unimplemented; this is a transport experiment, not evidence that any theatre is accessible.
