# Runtime source hold

Issue #16. Every built-in real connectivity probe is denied before proxy lookup,
DNS, request construction or HTTP transport setup. The policy reports
awaiting-permission for current candidates and disabled for unknown or deferred
sources. There is no live allowlist, environment override or CLI bypass.
The existing explicit --live flag cannot override this decision.

The diagnostic opener argument and UBS adapter callable remain trusted
test-injection seams; they are not sandboxing boundaries. The application
contains no real UBS transport implementation. Do not supply a network-backed
callable as a fixture. A future real transport must invoke the permission
gate before any external traffic, including DNS, and must enforce permitted
endpoint scope, request limits, timeout and retry rules. Activation requires a
separate reviewed change based on documented permission. A reply alone is
not permission.

This gate covers built-in application paths, not arbitrary tools or shell
commands run by an operator. Deployment is not authorized by this change.
