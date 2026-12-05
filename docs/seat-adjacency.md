# Seat adjacency

The graph consumes a complete normalized layout scoped to a source, performance and layout revision. It never uses printed seat numbers to infer adjacency.

- Confirmed: explicit provider adjacency, after the adapter has verified its meaning and scope. Edges between rows, sectors or segments are rejected, as are degrees above two and edges that skip a verified physical row position.
- Inferred: successive physical row positions in the same segment, with distance between 0.6 and 1.4 times the verified seat pitch. This is a conservative heuristic, not proof.
- Unknown: incomplete layout, missing physical order or pitch, or incompatible layout revision. No confirmed pairs are emitted.

The graph contains all seats, not only free seats. Pair search filters its edges by currently free IDs. Inferred pairs are opt-in. The caller must bind the inventory to the same verified layout revision and validate inventory freshness before querying. An empty pair result alone is not proof of no adjacent seats.

The implementation handles pairs only. Real provider layout semantics, aisle geometry, identity mapping and revision detection have not been verified. No automatic notifications or persistent graph cache exist yet.

Building inferred edges is O(N log N) worst case; scanning E edges is O(E). Geometry is intended to be rebuilt only when a verified layout changes.
