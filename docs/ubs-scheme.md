# UBS scheme research

A manually initiated public purchase page request produced a flat hall scheme with seat identifiers, hall/area identifiers, row and seat labels, coordinates, raw price, price category, unavailable flag, special-seat fields and category summaries. A separate one-shot retrieval returned the same schema. The manually inspected sample had 746 unique seat IDs; the positive-price categories reconciled exactly with seat-level counts. Unpriced unavailable seats were outside those categories. The reported available count differed by one from an earlier aggregate response; the reason is not established.

The offline research decoder validates the flat shape, expected total, seat identity, finite coordinates, flags and category count reconciliation. It rejects unsupported sector-only layouts, missing or contradictory fields and oversized payloads. It retains raw prices and unavailable flags, and marks special-seat indicators without interpreting their purchase constraints. Synthetic fixtures only; no captured provider payloads or host details are published.

No seat is promoted to the provider-neutral inventory contract. Source event identity is not echoed in the scheme body; the hall scheme ID is not a revision. The decoder does not establish source freshness, lock completeness, fee-inclusive currency units, or provider authorization. A visually matching straight-row pair is preliminary geometry evidence, not a general adjacency rule. Never derive confirmed edges from printed numbering alone.

Next: replay the full captured sample privately, verify displayed prices and selectable state without reserving seats, examine layout/identity changes, and establish access scope and rate limits before any regular collection. No network adapter, notification or deployment is enabled.

## Private replay and geometry

A local replay of the captured flat sample accepted all 746 seats and reported 334 available. All 334 positive-price available seats had matching ruble-denominated display labels, and all 412 unavailable seats had an unavailable display label. This establishes displayed currency for this sample, not fee-inclusive checkout totals or lock completeness. There were 63 distinct area/row groups: 29 horizontal and 34 vertical. All were axis-aligned with unique coordinates and printed numbers within each group. Unit spacing yielded 676 candidate edges; seven larger gaps were excluded. Of those edges, 266 joined two reported available seats. These are overlapping inferred candidates, not independently purchasable pairs or confirmed edges.

The offline pair helper deliberately restricts inference to straight rows, exact unit spacing, consecutive numeric labels, identical area/row identity, ordinary seats and positive prices. It refuses ambiguous rows. The pitch is sample-specific; a different layout may need a different validated policy. No captured payload or target infrastructure details are committed.
