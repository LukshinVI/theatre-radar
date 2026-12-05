# Security Policy

Report suspected vulnerabilities privately through GitHub private vulnerability reporting when available. Do not disclose exploitable findings, secrets or personal information in public issues.

## Repository boundaries

Never commit credentials, session cookies, API tokens, private keys, internal host details, production databases, raw user information or unredacted diagnostic logs. Use synthetic fixtures and placeholder configuration.

Runtime secrets belong in the deployment environment. Treat accidentally committed secrets as compromised and rotate or revoke them before cleaning up history.

## Application boundaries

Validate all external data, enforce bounded response sizes and timeouts, respect provider restrictions and rate limits, isolate test and production state, and avoid automatic purchases or bypassing access controls. No LLM is required at runtime.

## Supported versions

The project is in research. No production release or security support commitment has been established.
