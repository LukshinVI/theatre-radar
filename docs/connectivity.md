# Connectivity diagnostics

The one-shot probe is deliberately separate from inventory validation. It does not claim tickets are available or sold out, even after a successful HTTP response.

After checking that access is permitted, run a single explicit diagnostic:

```bash
python -m theatre_radar.diagnostics --live --source lenkom
```

The source registry includes Lenkom, Maly, Vakhtangov, Bolshoi, Yandex Afisha and Ticketland. These are research targets, not verified integrations. The probe makes no automatic retries, does not follow redirects, uses a 10-second socket timeout and caps response reads at 2,000,001 bytes. The socket timeout is not a hard end-to-end deadline. Reports include HTTP status, transport classification, bytes read when successful, CPU and wall time; no response body or exception detail is printed.

CI exercises injected mock responses only. Source rules and target-host connectivity remain to be verified. No live polling is configured.
