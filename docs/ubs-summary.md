# UBS event summary research

The public Maly Theatre playbill references a UBS frontend. A manually supplied one-shot response from the public sale-status UI interface was observed to contain an event-keyed JSON object with event identity, sales flags/status, total seat count, available seat count and notification-related flags. Both sold_out with a zero count and available with a positive count have been observed in manually supplied responses. No provider timestamp, seat identities, price or adjacency evidence was present.

The offline decoder uses synthetic fixtures shaped after that observed schema. It validates the entire requested batch, refuses missing or extra identities, duplicate keys, malformed types, contradictions and excessive payloads. Its defensive limits (100 events, 100 kB, 100,000 seats per event) are local provisional limits, not provider quotas. Receipt time is recorded separately from unknown source freshness. Unrecognized positive status values are not interpreted as verified availability. No summary is converted to the seat-level inventory contract.

The implementation does not initiate network requests, schedule polling, or deliver notifications. No raw target-host outputs or original JavaScript are included.

Remaining gates: cross-check a positive aggregate observation via the ordinary official purchase UI, bind IDs to dates, compare counts against current selectable inventory, obtain price/seat/layout evidence and establish permitted automation scope and quotas. Aggregate counts alone cannot support adjacent-seat or price-filtered alerts. A response with sales closed is not proof of every seat having been sold.
