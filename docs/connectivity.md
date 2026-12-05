# Connectivity diagnostics

The one-shot probe is deliberately separate from inventory validation. It does not claim tickets are available or sold out, even after a successful HTTP response.

After checking that access is permitted, run a single explicit diagnostic:

```bash
timeout --kill-after=2s 20s python -m theatre_radar.diagnostics --live --source lenkom
```

The source registry includes Lenkom, a dated Mosbilet widget example, Maly, Vakhtangov, Bolshoi, Yandex Afisha and Ticketland documentation. These are research targets, not verified integrations. The probe makes no automatic retries, does not follow redirects, uses a 10-second socket timeout and caps response reads at 2,000,001 bytes. The socket timeout is not a hard end-to-end deadline. Reports include HTTP status, transport classification, bytes read when successful, CPU and wall time; no response body or exception detail is printed.

The default opener refuses configured proxies before making any request; it does not change proxy settings or routing. The diagnostic tests exercise injected mock responses and opener configuration only. DNS, TLS and timeout failures are classified separately. See [source research](source-research.md) and [target preflight](target-preflight.md). Source rules and target-host connectivity remain to be verified. No live polling is configured.
