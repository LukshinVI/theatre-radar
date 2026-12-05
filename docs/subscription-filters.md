# Optional subscription filters

Issue #30. The Russian button workflow exposes date range, venue-local
weekday, exact normalized city identity and exact normalized layout sector
identities. Optional filters can be opened from creation confirmation or
edited independently on an existing subscription. Quantity, price, adjacency,
selector identity, pause state and unrelated filters are preserved.

Date inputs are DD.MM.YYYY or DD.MM.YYYY - DD.MM.YYYY, inclusive Moscow
calendar dates converted to a half-open instant range. Weekdays apply to the
performance's venue-local datetime, not the UTC day. City choices may come
from configured city targets or an explicitly entered exact catalog identifier;
a city-only primary target cannot be removed by editing filters. Sector
identifiers are entered separated by semicolons (up to eight). No fuzzy
matching, guessed sector mapping or automatic discovery is implemented.
A missing or mismatched verified sector layout yields no matching option.
City and sector names in a live source must be normalized by a reviewed
adapter before those filters can work against real inventory.

Existing date/sector values are preserved on ordinary quantity/price edits.
The display abbreviates extremely long pre-existing sector lists only; the
full stored list is not silently truncated. All changes remain owner-scoped
and revision-checked. No schema migration, real inventory lookup, ticket
provider call or deployment.
