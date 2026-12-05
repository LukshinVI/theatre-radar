# Source access review — 2026-12-05

This follow-up distinguishes official announcements, public catalog evidence, documented partner interfaces and actual seat-level observations. The first three do not establish the fourth. All provider access remains unapproved for continuous monitoring.

## Material findings

| Source | Evidence inspected | Decision |
|---|---|---|
| Lenkom / Mosbilet | [Production](https://lenkom.ru/shows/yunona-i-avos), [January sale announcement](https://lenkom.ru/news/otkrytie-prodazh-na-spektakli-yanvarya-2027), [January 3 performance](https://lenkom.ru/tickets/03-01-2027), [official partner list](https://lenkom.ru/about/tickets-info). The linked widget could not be retrieved by the web reader. The heading and page title disagree on year. | First candidate for permitted inventory investigation. Do not equate inaccessible widget or inconsistent metadata with sold out. |
| Maly | [Date selection](https://www.maly.ru/checkout/select-date?performance_id=511) gives six distinct dates; repeated mobile/desktop rows require deduplication. The first purchase link resolves to a generic listing in the reader. [Sales rules](https://www.maly.ru/tickets/rules), sections 4 and 5, identify Ticketland, Yandex Afisha and Kassir.ru as authorized partners, allow associated service fees up to 10% and describe cancellation of unpaid bookings, including a seven-day cutoff. | Direct and official partner channels are separate research candidates. Booking-release windows are a hypothesis for monitoring prioritization, not proof of seats. Total price including fees must be verified. |
| Vakhtangov | [Onegin](https://vakhtangov.ru/show/onegin/) lists five dated performances (December 10, January 9 and 31, February 12 and 15). The [January 9 purchase page](https://vakhtangov.ru/tickets/buy/?datetime=2027-01-09-19-00-00&stageuid=main) exposes only the purchase shell in the reader. [Official ticket information](https://vakhtangov.ru/tickets/) names Ticketland. [January announcement](https://vakhtangov.ru/news/bilety-na-yanvar-2027/) was published October 28 and specifies sales opening October 30 at 12:00 for the main stage and 15:00 for other stages. | Catalog and opening announcements are useful; inventory remains unknown. |
| Bolshoi / Afisha.ru | [Official theatre announcement dated November 28](https://max.ru/bolshoi/AaIhz_CzVmo) confirms Afisha.ru as a sales channel for Historic Stage performances except special programs, with simultaneous opening. [Afisha confirmation](https://daily.afisha.ru/news/115552-bilety-na-istoricheskuyu-scenu-bolshogo-teatra-poyavilis-na-afishe/amp/). [Afisha partner documentation](https://wiki.afisha.ru/ru/afisha-tickets/sales) points to an organizer schedule API, but the [API documentation](https://api.afisha.ru/index.html) was inaccessible to the reader. | Add Afisha.ru as an official alternative research lead; it is not Yandex Afisha. No seat API or independent quota established. Direct protected purchase flow remains on hold; special programs are excluded from the partner announcement. |
| Ticketland | [External API](https://external-api.ticketland.ru/?lang=en) documents authenticated repertoire, layout and free-ticket methods; cache intervals 30, 60 and 5 minutes respectively. [User agreement](https://www.ticketland.ru/landing/useragreement/) reviewed as a consumer document, not a partner authorization. | Partner credentials and approved use are required. No free anonymous access established. |
| Yandex Afisha / Yandex Tickets | [Agent API](https://yandex.ru/dev/tickets/agent/doc/ru/concepts/?lang=ru), [gateway setup](https://yandex.ru/support/tickets/ru/manage/gateways), [YAGA Light](https://yandex.ru/dev/afisha/yaga_in/doc/ru/ref_light/), [consumer terms](https://yandex.ru/legal/afisha_termsofuse/). YAGA Light returns counts by category, not seat identities; its direction is partner-to-Yandex, not an anonymous external inventory interface. | Do not mistake organizer/gateway contracts for public inventory APIs. |
| PRO.Culture.RF | [Platform](https://pro.culture.ru/) offers event information to information partners; [API documentation](https://pro.culture.ru/new/api/documentation) search extract specifies a partnership-issued key, but direct retrieval failed. | Potential catalog-only integration; eligibility, current terms, actual target coverage and costs unverified. No seat-level availability evidence. |

Theater consumer sales rules and partner agreements serve different purposes. No reviewed evidence grants Theatre Radar unrestricted automated collection. Public readability is not consent, and no absence of a prohibition in a text search is treated as permission.

## Geographic access

A [November 20, 2026 measurement report](https://te-st.org/2026/11/20/stopvpn/) shows that unrelated Russian services may behave differently by hosting network, subnet and country, including German data-center connections. It does not measure our theatre inventory endpoints. [April 27 reporting on the ministry statement](https://www.rbc.ru/technology_and_media/27/04/2026/69ef17249a79476842759018) also describes access variability. Neither establishes reachability from the intended host.

Web-reader retrieval succeeded for several official catalog pages but not the Mosbilet iframe or Afisha API documentation. The reader's egress location, caching and fetch behavior are not controlled. No direct geographic measurement or actual target-host access was performed in this review. A failed reader request is not evidence of geographic blocking.

For a future approved one-shot verification, classify DNS, TLS, timeout, HTTP denial, rate limiting, redirect, application challenge and valid response separately. Record only sanitized status and duration, never cookies, tokens, private data or host identifiers in public Git. Stop on access denial or challenge; do not disable TLS, rotate identities, bypass protections, alter existing VPN configuration or buy another host to circumvent them.

## Product evidence classes

- Sale opening announcement: an organizer announces a start time. It is not current inventory.
- Catalog observation: a production or performance exists. A purchase link does not imply free seats.
- Quantity-only evidence: a permitted source reports available counts; cannot establish a particular seat or adjacent pair.
- Verified seat inventory: a permitted source reports identifiable, fresh, complete seat data with lock semantics and price provenance; only this can support the current seat-level claim.

Any lower-evidence notification must be clearly labeled and separately opt-in. No architecture change or fallback notification is enabled by this document.

## Decision and gates

Public-source research is complete for this pass; all live inventory gates remain open. Prioritize Lenkom/Mosbilet, Maly and its authorized partners, then Vakhtangov/Ticketland. Afisha.ru is an additional Bolshoi candidate, not a replacement for special programs. Consider PRO.Culture.RF only if a permitted catalog feed would reduce duplicated discovery work.

No partner outreach, credentials, purchase, paid service, live polling or target-host changes were performed. Before any real collection: verify permission and scope, obtain one legitimate response, cross-check seat identity and prices with the official user interface, establish lock/freshness semantics and approved rate limits, and check target-host access. A catalog-only product is not an acceptance substitute for the requested returned-seat monitor.

## UBS-specific follow-up

See [Maly / UBS access decision](ubs-access-decision.md). The published UBS agreement contains restrictions on automated monitoring; scheduled UI access is NO-GO pending explicit authorization or an approved alternative. Earlier technical evidence does not supersede this restriction.

## Cross-provider terms review

See the [provider access matrix](provider-access-matrix.md) for updated agreement clauses and API-specific decisions. No inventory provider is cleared for automated access. UBS inventory API calls, including one-shot diagnostics, remain on hold pending operator clarification.
