# Maly / UBS access decision — 2026-12-05

Issue #3, production gate. This is a technical access assessment, not legal advice.

## Published evidence

- The [UBS user agreement](https://ubsystem.ru/system/soglashenie) is dated 1 December 2024 and identifies its update as 12 December 2024. Section 1.1 extends its stated scope to related sites; section 4.4.1 prohibits automated or equivalent collection/monitoring of site content, section 4.4.3 restricts obtaining material outside the provided navigation, and section 5.2 restricts reproduction and redistribution without prior written consent. Sections 4.1.2 and 7.4 describe access restrictions. The precise applicability to the theatre-specific purchase UI should be confirmed by the operator; it must not be assumed exempt.
- The [UBS system description](https://ubsystem.ru/system), [integration description](https://ubsystem.ru/system/function) and [connection information](https://www.ubsystem.ru/connection) describe contractual integration and agent API access. They do not establish an anonymous notification-only API, a free tier, a published read quota, or permission to republish seat information.
- The [Maly sales rules](https://www.maly.ru/tickets/rules) regulate purchasing, booking and returns. Section 3 describes the official purchase flow; it does not grant this independent project permission to monitor the underlying ticket service.
- Official contact routes: [UBS contacts](https://ubsystem.ru/contacts) and [Maly technical support](https://www.maly.ru/tickets/support). Operator clarification is pending; no inventory API calls are authorized while the hold is in effect.
- The web reader could not retrieve robots.txt for the Maly or theatre-specific UBS host. This does not establish a robots rule or a permission grant.

## Decision: HOLD for all UBS inventory API requests

Prior manually supplied aggregate and seat-scheme evidence demonstrates technical feasibility only. The public agreement contains a material restriction on automated monitoring. Do not make any UBS inventory API requests, including one-shot diagnostics, or enable automated browser polling while authorization remains unresolved. A response alone does not automatically lift the hold; verify its scope first. Do not route via alternate IPs, browser impersonation, or another provider to bypass the restriction. No external traffic or reservation operations are needed to continue offline work.

Seek an explicitly authorized read-only feed or documented written exception covering the intended source, data fields, permitted recipients and display/redistribution, quotas, caching, credentials, and fees. A general partner API or sale contract is not by itself authorization for this use. The project does not buy or resell tickets. Pricing for the intended monitoring-only access remains unknown; do not purchase a service without explicit approval.

## Technical questions remaining

- Verified event identity, local date/venue/city, official purchase link and catalog completeness.
- Source timestamp or freshness SLA, cache behavior, temporary holds and their relationship to reported availability.
- Interpretation of sold-out, partial, off-sale and unsupported layouts.
- Displayed face value versus final checkout price and fees.
- Layout change semantics and reliable adjacency evidence.

A successful HTTP response, permissive CORS and a zero count are not answers to these questions. Maintain the offline research/verified inventory separation. Work on catalog storage, UI, outbox, synthetic integration and operational controls can continue independently. If access is not available on acceptable terms, assess other authorized sources rather than shipping an unapproved polling implementation.

Review date: 2026-12-05. No personal information, private captures or infrastructure details are published.
