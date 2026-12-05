# Source feasibility research

Reviewed 2026-12-05 using public web pages. This is a dated evidence record, not a live adapter or an inventory snapshot. Public visibility is not permission for automated polling.

| Source | Verified observation | Remaining gate |
|---|---|---|
| Lenkom | [Production page](https://lenkom.ru/shows/yunona-i-avos) exposes dated performance links. [Example performance](https://lenkom.ru/tickets/03-01-2027) embeds a Mosbilet widget on tickets-external.mos.ru. | Raw widget response and access rules are not verified; no free-seat data obtained. |
| Maly | [Production page](https://www.maly.ru/spectacle/view?name=annakarenina) links to [date selection](https://www.maly.ru/checkout/select-date?performance_id=511), listing six dates from December 2026 to February 2027. The public link resolves to a generic [purchase page](https://www.maly.ru/buy-tickets) in the web reader. | Session routing, seat contract and automated access permission unverified. |
| Vakhtangov | [Production page](https://vakhtangov.ru/show/onegin/) provides dated purchase links. [Example](https://vakhtangov.ru/tickets/buy/?datetime=2027-01-09-19-00-00&stageuid=main) exposes only the purchase shell in the web reader. [Official ticket information](https://new.vakhtangov.ru/tickets/) identifies Ticketland as a ticket partner. | Inventory contract and automated access permission unverified. |
| Ticketland | [External API](https://external-api.ticketland.ru/?lang=en) documents repertoire, venue layout and ticket reads, authenticated with partner credentials. Its documented ticket status cache is five minutes. | No authorized credentials or agreement; do not call partner endpoints. |
| Bolshoi | The theatre's [official channel](https://t.me/s/bolshoi_theatre?before=8433) describes protections against automated ticket purchases. | Current rules and permissible notification-only access need verification. No bypass or automated purchase. |

[Lenkom's official ticket information](https://lenkom.ru/about/tickets-info) names Mosbilet, Afisha, Ticketland and Yandex Afisha as authorized ticket partners. That authorization applies to the listed partners, not this project.

The Vakhtangov [repertoire change notice](https://vakhtangov.ru/news/vnimanie-izmeneniya-v-repertuare/) describes returned tickets becoming available through the theatre. This supports the product use case, not an inventory API claim.

The Lenkom widget link carries event ID 68564 and performance ID 60587506. The linked page has a 2027 visible heading but a 2026 HTML title in the web reader. Treat metadata conflicts as unresolved; require a verified source identity and timestamp rather than inferring the year from the page title.

## Direct execution constraint

A single DNS resolution attempt per host in the current development sandbox failed with gaierror (-3) for lenkom.ru, www.maly.ru, vakhtangov.ru, tickets-external.mos.ru and bolshoi.ru. The web reader could retrieve public repertoire pages but not the Mosbilet widget. These are execution-environment limitations; they do not prove the hosts are inaccessible from the deployment target.

## Decision

Prioritize Lenkom/Mosbilet as the first research candidate because the public performance-to-widget mapping is explicit. Maly is the second candidate; authorized Ticketland access is a separate option if available. Bolshoi remains on hold pending access review. Do not implement invented seat schemas or poll on a schedule before verification.

Production gate: obtain a real authorized read of seat IDs, current availability and prices; cross-check against the same performance's official user interface; establish locks, completeness, fee semantics, freshness, rate limits and permission. An empty inventory or a booking link alone cannot satisfy this gate.

## Follow-up

See [the December 5 access review](source-access-review.md) for updated official partner channels (including Afisha.ru for Bolshoi Historic Stage), Maly booking rules, alternative catalog feeds and geographic evidence limits. The earlier Bolshoi hold applies to direct protected flows, not a claim that no authorized alternative exists.
